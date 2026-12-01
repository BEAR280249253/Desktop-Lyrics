import json
import sqlite3
import tempfile
from pathlib import Path

from ncm_taskbar_lyrics.likes import (
    OfficialLikes,
    is_song_liked,
    read_star_track_ids,
    star_playlist_id_from_host_resource,
    track_ids_from_playlist_row,
)


STAR_ID = "555"
HOST = {
    "uniKey": "async:hostResource",
    "data": {
        "starPlaylistId": STAR_ID,
        "createPlaylist": [
            {"id": STAR_ID, "specialType": 5, "trackCount": 3, "name": "liked"},
            {"id": "999", "specialType": None, "trackCount": 10, "name": "other"},
        ],
    },
}


def _make_webdb(path: Path, *, host=HOST, tracks=None, extra_playlists=None) -> Path:
    if tracks is None:
        tracks = [{"id": "100", "v": 0}, {"id": "200", "v": 1}, "300"]
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE persistentModel (uniKey TEXT PRIMARY KEY, jsonStr TEXT, time INTEGER, clearTime INTEGER)")
    con.execute("CREATE TABLE playlistTrackIds (id TEXT PRIMARY KEY, jsonStr TEXT)")
    con.execute("INSERT INTO persistentModel(uniKey, jsonStr) VALUES (?, ?)", ("async:hostResource", json.dumps(host)))
    con.execute(
        "INSERT INTO playlistTrackIds(id, jsonStr) VALUES (?, ?)",
        (STAR_ID, json.dumps({"id": STAR_ID, "trackIds": tracks, "updateTime": 1})),
    )
    for pid, body in extra_playlists or []:
        con.execute("INSERT INTO playlistTrackIds(id, jsonStr) VALUES (?, ?)", (pid, json.dumps(body)))
    con.commit()
    con.close()
    return path


def test_star_id_prefers_star_playlist_id():
    assert star_playlist_id_from_host_resource(HOST) == STAR_ID


def test_star_id_falls_back_to_special_type_5():
    payload = {"data": {"createPlaylist": [{"id": "1", "specialType": 0}, {"id": "42", "specialType": 5}]}}
    assert star_playlist_id_from_host_resource(payload) == "42"
    assert star_playlist_id_from_host_resource({"data": {}}) is None


def test_track_ids_parse_dicts_and_plain_values():
    ids = track_ids_from_playlist_row({"trackIds": [{"id": "100", "v": 0}, "200", {"trackId": "300"}]})
    assert ids == {"100", "200", "300"}
    assert track_ids_from_playlist_row({"trackIds": []}) == set()
    assert track_ids_from_playlist_row(None) is None


def test_is_liked_reads_star_playlist_only():
    with tempfile.TemporaryDirectory() as folder:
        db = _make_webdb(
            Path(folder) / "webdb.dat",
            extra_playlists=[("999", {"trackIds": [{"id": "800"}]})],
        )
        assert is_song_liked("100", path=db) is True
        assert is_song_liked("200", path=db) is True
        assert is_song_liked("300", path=db) is True
        assert is_song_liked("800", path=db) is False  # in another playlist only
        assert is_song_liked("404", path=db) is False
        assert is_song_liked(None, path=db) is None


def test_missing_or_unreadable_returns_none():
    with tempfile.TemporaryDirectory() as folder:
        missing = Path(folder) / "nope.dat"
        assert read_star_track_ids(missing) is None
        assert is_song_liked("100", path=missing) is None
        empty = Path(folder) / "empty.dat"
        con = sqlite3.connect(empty)
        con.execute("CREATE TABLE persistentModel (uniKey TEXT, jsonStr TEXT)")
        con.execute("CREATE TABLE playlistTrackIds (id TEXT, jsonStr TEXT)")
        con.commit()
        con.close()
        assert is_song_liked("100", path=empty) is None


def test_official_likes_cache_and_presume():
    with tempfile.TemporaryDirectory() as folder:
        db = _make_webdb(Path(folder) / "webdb.dat")
        store = OfficialLikes(db, ttl_s=30)
        assert store.is_liked("100") is True
        assert store.is_liked("404") is False
        store.presume("404", True, confirm_s=30)
        assert store.is_liked("404") is True  # optimistic, even after a forced stale re-read
        store.refresh(force=True)
        assert store.is_liked("404") is True
        store.presume("404", True, confirm_s=-1)
        assert store.is_liked("404", force=True) is False  # confirmation window expired


def test_presume_holds_until_official_catches_up():
    with tempfile.TemporaryDirectory() as folder:
        db = _make_webdb(Path(folder) / "webdb.dat")
        store = OfficialLikes(db, ttl_s=0)
        assert store.is_liked("100") is True
        store.presume("100", False, confirm_s=30)
        # A forced re-read still sees the old official row; keep the optimistic value.
        assert store.is_liked("100", force=True) is False
        # Once the official list drops the song, the pending state clears.
        db.unlink()
        _make_webdb(db, tracks=[{"id": "200", "v": 0}])
        assert store.is_liked("100", force=True) is False
        assert store._pending is None

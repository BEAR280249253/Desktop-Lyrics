import json
import sqlite3
import tempfile
from pathlib import Path

from ncm_taskbar_lyrics.covers import (
    cover_url_for_song,
    cover_url_from_obj,
    cover_url_from_playing_list,
    cover_url_from_webdb,
    is_http_url,
    sized_cover_url,
)


PIC = "https://p3.music.126.net/example/cover.jpg"
OTHER = "https://p4.music.126.net/example/other.jpg"


def test_only_http_cover_fields_are_accepted():
    assert cover_url_from_obj({"album": {"picUrl": PIC}}) == PIC
    assert cover_url_from_obj({"track": {"album": {"cover": OTHER}}}) == OTHER
    assert cover_url_from_obj({"album": {"picUrl": "file://local"}}) is None
    assert cover_url_from_obj({"album": {"imageUrl": PIC}}) is None  # not a cover field we trust
    assert cover_url_from_obj({"album": {"picUrl": 123}}) is None
    assert is_http_url(PIC) is True
    assert is_http_url("/local/path") is False


def test_playing_list_matches_song_id_only():
    payload = {
        "list": [
            {"id": "111", "track": {"album": {"picUrl": OTHER}}},
            {"trackId": "486068399", "track": {"album": {"picUrl": PIC, "name": "All My Life"}}},
        ]
    }
    assert cover_url_from_playing_list(payload, "486068399") == PIC
    assert cover_url_from_playing_list(payload, "111") == OTHER
    assert cover_url_from_playing_list(payload, "000") is None
    assert cover_url_from_playing_list(payload, "") is None


def test_webdb_and_fallback_order():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        playing = root / "playingList"
        playing.write_text(json.dumps({"list": [{"id": "10", "album": {"picUrl": PIC}}]}), encoding="utf-8")
        db = root / "webdb.dat"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE dbTrack (id TEXT PRIMARY KEY, jsonStr TEXT)")
        con.execute("CREATE TABLE historyTracks (id TEXT PRIMARY KEY, jsonStr TEXT)")
        con.execute("INSERT INTO dbTrack(id, jsonStr) VALUES (?, ?)", ("20", json.dumps({"album": {"picUrl": OTHER}})))
        con.commit()
        con.close()
        assert cover_url_from_webdb(db, "20") == OTHER
        assert cover_url_from_webdb(db, "10") is None
        # cached lyric URL wins
        assert cover_url_for_song("10", cached_url=PIC, playing_list_paths=[playing], webdb_path=db) == PIC
        # otherwise playing list, then webdb
        assert cover_url_for_song("10", playing_list_paths=[playing], webdb_path=db) == PIC
        assert cover_url_for_song("20", playing_list_paths=[playing], webdb_path=db) == OTHER
        assert cover_url_for_song("99", playing_list_paths=[playing], webdb_path=db) is None
        assert cover_url_for_song(None, cached_url=None) is None


def test_sized_cover_url_only_rewrites_netease_cdn():
    raw = "https://p3.music.126.net/example/cover.jpg"
    assert sized_cover_url(raw) == raw + "?param=400y400"
    assert sized_cover_url(raw, side=200) == raw + "?param=200y200"
    already = raw + "?param=200y200"
    assert sized_cover_url(already) == already
    other = "https://example.com/cover.jpg"
    assert sized_cover_url(other) == other
    assert sized_cover_url(None) is None
    assert sized_cover_url("file://local") == "file://local"

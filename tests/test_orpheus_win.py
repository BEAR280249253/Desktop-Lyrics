from ncm_taskbar_lyrics.orpheus_win import _is_idle, _split_title


def test_split_title_uses_the_last_dash():
    title, artist = _split_title("Sucks Being Sober - Annika Wells")
    assert title == "Sucks Being Sober"
    assert artist == "Annika Wells"


def test_split_title_keeps_dashes_in_the_song_name():
    title, artist = _split_title("A - B - Artist")
    assert title == "A - B"
    assert artist == "Artist"


def test_idle_titles_are_ignored():
    assert _is_idle("网易云音乐")
    assert _is_idle("Orpheus")
    assert not _is_idle("Sucks Being Sober - Annika Wells")

import json
from pathlib import Path

from ncm_taskbar_lyrics.orpheus_win import (
    _LocalTrack,
    _StartState,
    _guess_start_time,
    official_temp_name,
    lyric_cache_matches_track,
    read_official_lyric_cache,
    reset_orpheus_clock,
)


def _track(**kwargs):
    base = dict(song_id="1", title="Let You Down", artist="The Material", album="What We Are", duration_ms=223876)
    base.update(kwargs)
    return _LocalTrack(**base)


def _write_lyric(path: Path, lines: str) -> None:
    path.write_text(json.dumps({"code": 200, "lrc": {"lyric": lines}}), encoding="utf-8")


def test_lyric_cache_matches_title_or_reference_lines():
    let_you = "[00:08.30]So here we're again\n[00:29.87]I've been crying on the floor\n"
    assert lyric_cache_matches_track(let_you, "Let You Down", "The Material") is False
    assert lyric_cache_matches_track(
        let_you,
        "Let You Down",
        "The Material",
        ["So here we're again", "I've been crying on the floor", "Can you hear me now?"],
    )
    ours = "[00:01.12]曾经的我们 - 小阿七\n[00:19.59]下了班回家的仓促\n"
    assert lyric_cache_matches_track(ours, "曾经的我们", "小阿七")


def test_guess_ignores_previous_song_newest_file(tmp_path):
    reset_orpheus_clock()
    previous = tmp_path / "aaa_old"
    current = tmp_path / "bbb_new"
    now = 1_000_000.0
    # Previous song's lyrics are still the newest-but-one... actually newest if current not written yet.
    _write_lyric(previous, "[00:01.12]曾经的我们 - 小阿七\n[00:19.59]下了班回家的仓促\n")
    previous.touch()
    import os
    os.utime(previous, (now - 218, now - 218))
    track = _track()
    refs = ["So here we're again", "I've been crying on the floor", "Can you hear me now?"]
    # Title just changed; only the previous file exists and is 218s old (within new duration).
    guess = _guess_start_time(track, now=now, near_time=now, temp=tmp_path, reference_texts=refs)
    assert guess.started is None
    assert guess.matched is False

    _write_lyric(current, "[00:08.30]So here we're again\n[00:29.87]I've been crying on the floor\n[00:35.43]Can you hear me now?\n")
    os.utime(current, (now - 1.2, now - 1.2))
    guess = _guess_start_time(track, now=now, near_time=now, temp=tmp_path, reference_texts=refs)
    assert guess.matched is True
    assert guess.started == now - 1.2


def test_guess_uses_very_recent_unmatched_file(tmp_path):
    import os

    path = tmp_path / "fresh"
    _write_lyric(path, "[00:10.00]Unrelated English line without the title\n")
    now = 5_000_000.0
    os.utime(path, (now - 0.8, now - 0.8))
    guess = _guess_start_time(_track(), now=now, near_time=now, temp=tmp_path, reference_texts=[])
    assert guess.matched is False
    assert guess.started == now - 0.8


def test_guess_rejects_matched_file_too_old_on_track_switch(tmp_path):
    import os

    path = tmp_path / "prefetch"
    _write_lyric(path, "[00:08.30]So here we're again\n[00:29.87]I've been crying on the floor\n[00:35.43]Can you hear me now?\n")
    now = 8_000_000.0
    os.utime(path, (now - 27, now - 27))
    refs = ["So here we're again", "I've been crying on the floor", "Can you hear me now?"]
    switched = _guess_start_time(_track(), now=now, near_time=now, temp=tmp_path, reference_texts=refs)
    assert switched.started is None
    attached = _guess_start_time(_track(), now=now, near_time=None, temp=tmp_path, reference_texts=refs)
    assert attached.matched is True
    assert attached.started == now - 27



def _write_official(path: Path, lines: str, translated: str = "", **extra) -> None:
    payload = {"code": 200, "lrc": {"lyric": lines}, "tlyric": {"lyric": translated}}
    payload.update(extra)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_official_cache_uses_md5_song_id_filename(tmp_path):
    wanted = "[00:08.30]So here we're again\n[00:29.87]I've been crying on the floor\n"
    other = "[00:01.12]曾经的我们 - 小阿七\n[00:19.59]下了班回家的仓促\n"
    _write_official(tmp_path / official_temp_name("999"), wanted, "[00:08.30]我们又在这里了\n")
    # Newest file belongs to a different song.
    previous = tmp_path / official_temp_name("111")
    _write_official(previous, other)
    import os
    os.utime(previous, (9_000_000, 9_000_000))
    current = tmp_path / official_temp_name("999")
    os.utime(current, (8_000_000, 8_000_000))
    found = read_official_lyric_cache("Let You Down", "The Material", "999", temp=tmp_path)
    assert found is not None
    original, translated = found
    assert "So here we're again" in original
    assert "我们又在这里了" in translated


def test_official_cache_matches_payload_song_id(tmp_path):
    path = tmp_path / "not-the-md5-name"
    _write_official(
        path,
        "[00:08.30]So here we're again\n[00:29.87]I've been crying on the floor\n",
        songId="4391095",
    )
    found = read_official_lyric_cache("Ignored Title", "Ignored", "4391095", temp=tmp_path)
    assert found is not None
    assert "So here we're again" in found[0]


def test_official_cache_rejects_newest_wrong_track(tmp_path):
    import os

    previous = tmp_path / "newest"
    _write_official(previous, "[00:01.12]曾经的我们 - 小阿七\n[00:19.59]下了班回家的仓促\n")
    now = 7_000_000.0
    os.utime(previous, (now - 0.4, now - 0.4))
    found = read_official_lyric_cache(
        "Let You Down",
        "The Material",
        "4391095",
        temp=tmp_path,
        reference_texts=["So here we're again", "I've been crying on the floor"],
    )
    assert found is None
    # Without a song id, title/artist still must match the file.
    by_title = read_official_lyric_cache("曾经的我们", "小阿七", None, temp=tmp_path)
    assert by_title is not None
    assert "下了班回家的仓促" in by_title[0]

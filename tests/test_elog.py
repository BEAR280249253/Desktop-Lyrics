from __future__ import annotations

from ncm_taskbar_lyrics.elog import (
    ElogMachine,
    ElogTrack,
    ElogWatcher,
    encode_elog,
    events_from_bytes,
    extract_json,
    make_track,
    parse_elog_header,
    parse_elog_line,
    smtc_clock_usable,
)
from ncm_taskbar_lyrics.models import MediaSnapshot
from ncm_taskbar_lyrics.playback import PlaybackModel
from ncm_taskbar_lyrics.store import Settings


PID = 6672
TS = 1_000_000
NOW = 1_700_000_000_000
TICK = 1_000_500


def _header(wall: str | None = None, ts: int = TS) -> str:
    suffix = f" [{wall}]" if wall else ""
    return f"[{PID}:1:1201/120000:{ts}:INFO:app.cpp(1231)]{suffix}"


def _line(body: str, wall: str | None = None, ts: int = TS) -> str:
    return f"{_header(wall, ts)} {body}"


def _kw():
    return {"now_ms": NOW, "tick_ms": TICK}


def _track_json(song_id="1985705551", name="仗着", artist="陈壹千", album="仗着", duration=218333):
    return (
        '{"track":{"id":"%s","name":"%s","duration":%s,'
        '"artists":[{"name":"%s"}],"album":{"name":"%s"}}}'
        % (song_id, name, duration, artist, album)
    )


def test_encode_decode_roundtrip_and_header():
    line = _line('【playing】,"setPlayingPosition",12.5')
    encoded = encode_elog(line + "\n")
    assert b"\n" not in encoded
    events = events_from_bytes(encoded, **_kw())
    assert len(events) == 1
    assert events[0].type == "seek"
    assert events[0].position_sec == 12.5
    header = parse_elog_header(_header(), **_kw())
    assert header is not None
    assert header["pid"] == PID
    # ts is close to tick, so event time is close to NOW
    assert abs(header["event_time_ms"] - (NOW - (TICK - TS))) < 2
    drifted = parse_elog_header(_header(wall="2026-12-01 12:00:00"), **_kw())
    assert drifted is not None
    # Injected NOW is years away from the printed wall clock, so use the wall.
    assert drifted["wall_ms"] is not None
    assert drifted["event_time_ms"] == drifted["wall_ms"]


def test_parse_play_pause_seek_and_load_lines():
    play = parse_elog_line(
        _line(f'【playing】,"playOneTrackInPlayingList",{_track_json()}'),
        **_kw(),
    )
    assert play is not None and play.type == "play-one"
    assert play.track is not None
    assert play.track.song_id == "1985705551"
    assert play.track.title == "仗着"
    assert play.track.artist == "陈壹千"
    assert play.track.duration_ms == 218333

    privilege = parse_elog_line(
        _line(f'【playing】,"checkPlayPrivilege",{_track_json()}'),
        **_kw(),
    )
    assert privilege is not None and privilege.type == "set-playing"

    load = parse_elog_line(
        _line(
            '【playing】,"native播放资源load完成，开始播放",'
            '{"bitrate":320,"songId":"1985705551","musicurl":"https://example.invalid/secret"}'
        ),
        **_kw(),
    )
    assert load is not None and load.type == "native-load" and load.song_id == "1985705551"

    pause = parse_elog_line(_line('【playing】,"native播放state",2,"1985705551_AB"'), **_kw())
    assert pause is not None and pause.type == "status" and pause.status == 2
    resume = parse_elog_line(_line('【playing】,"native播放state",1,"1985705551_AB"'), **_kw())
    assert resume is not None and resume.status == 1

    seek = parse_elog_line(_line('【playing】,"setPlayingPosition",182'), **_kw())
    assert seek is not None and seek.position_sec == 182


def test_secrets_are_stripped_from_json():
    payload = extract_json(
        'x {"songId":"1","musicurl":"https://secret.example/signed","token":"abc","name":"ok"}'
    )
    assert payload is not None
    assert "musicurl" not in payload
    assert "token" not in payload
    assert payload["songId"] == "1"
    track = make_track({"id": "1", "name": "ok", "duration": 1000, "musicurl": "https://secret"})
    assert track is not None
    assert track.title == "ok"
    assert "http" not in repr(track)


def test_machine_play_pause_seek_resume_and_track_change():
    machine = ElogMachine()
    t0 = NOW
    play = parse_elog_line(
        _line(f'【playing】,"playOneTrackInPlayingList",{_track_json()}', ts=TS),
        now_ms=t0,
        tick_ms=TICK,
    )
    load = parse_elog_line(
        _line(
            '【playing】,"native播放资源load完成，开始播放",{"songId":"1985705551"}',
            ts=TS + 800,
        ),
        now_ms=t0,
        tick_ms=TICK,
    )
    machine.apply(play)
    machine.apply(load)
    # 30s after load completion (load ts is TS+800, event_time = t0 - (TICK-(TS+800)))
    load_event_time = load.event_time_ms
    snap = machine.snapshot(now_ms=load_event_time + 30_000)
    assert snap is not None
    assert snap.status == "playing"
    assert snap.clock_reliable is True
    assert abs(snap.position_ms - 30_000) <= 5
    assert snap.end_ms == 218333
    assert snap.genres == ("NCM-1985705551",)

    pause = parse_elog_line(
        _line('【playing】,"native播放state",2,"x"', ts=TS + 800 + 30_000),
        now_ms=t0,
        tick_ms=TICK,
    )
    machine.apply(pause)
    paused_at = pause.event_time_ms
    frozen = machine.snapshot(now_ms=paused_at + 20_000)
    assert frozen is not None and frozen.status == "paused"
    assert abs(frozen.position_ms - 30_000) <= 5

    seek = parse_elog_line(
        _line('【playing】,"setPlayingPosition",12.5', ts=TS + 800 + 50_000),
        now_ms=t0,
        tick_ms=TICK,
    )
    machine.apply(seek)
    after_seek = machine.snapshot(now_ms=seek.event_time_ms + 1000)
    assert after_seek is not None and after_seek.status == "paused"
    assert abs(after_seek.position_ms - 12_500) <= 5

    resume = parse_elog_line(
        _line('【playing】,"native播放state",1,"x"', ts=TS + 800 + 51_000),
        now_ms=t0,
        tick_ms=TICK,
    )
    machine.apply(resume)
    later = machine.snapshot(now_ms=resume.event_time_ms + 4000)
    assert later is not None and later.status == "playing"
    assert abs(later.position_ms - 16_500) <= 5

    nxt = parse_elog_line(
        _line(
            f'【playing】,"playOneTrackInPlayingList",'
            f'{_track_json("4391095","Let You Down","The Material","What We Are",223876)}',
            ts=TS + 200_000,
        ),
        now_ms=t0,
        tick_ms=TICK,
    )
    machine.apply(nxt)
    changed = machine.snapshot(now_ms=nxt.event_time_ms + 1000)
    assert changed is not None
    assert changed.title == "Let You Down"
    assert changed.position_ms <= 1100
    assert changed.end_ms == 223876


def test_preload_reconstructs_paused_and_seeked_position(tmp_path):
    t0 = NOW
    lines = [
        _line(f'【playing】,"playOneTrackInPlayingList",{_track_json()}', ts=TS),
        _line('【playing】,"native播放资源load完成，开始播放",{"songId":"1985705551"}', ts=TS + 1000),
        _line('【playing】,"setPlayingPosition",90', ts=TS + 20_000),
        _line('【playing】,"native播放state",2,"x"', ts=TS + 25_000),
    ]
    encoded = encode_elog("\n".join(lines) + "\n")
    path = tmp_path / "cloudmusic.elog"
    path.write_bytes(encoded)
    watcher = ElogWatcher(path)
    watcher.set_clock(t0, TICK)
    snap = watcher.poll()
    assert snap is not None
    assert snap.status == "paused"
    assert snap.title == "仗着"
    # seek to 90s, then immediately pause 5s later without more play time in preload
    # wait: after seek at TS+20s, playing, then 5s later pause -> pos = 90+5 = 95s
    assert abs(snap.position_ms - 95_000) <= 20


def test_watcher_reads_new_tail_events(tmp_path):
    path = tmp_path / "cloudmusic.elog"
    first = encode_elog(
        _line(f'【playing】,"playOneTrackInPlayingList",{_track_json()}', ts=TS) + "\n"
    )
    path.write_bytes(first)
    watcher = ElogWatcher(path)
    watcher.set_clock(NOW, TICK)
    snap = watcher.poll()
    assert snap is not None and snap.status == "playing"
    start = snap.position_ms
    tail = encode_elog(
        _line('【playing】,"setPlayingPosition",40', ts=TS + 10_000) + "\n"
        + _line('【playing】,"native播放state",2,"x"', ts=TS + 10_000) + "\n"
    )
    with path.open("ab") as handle:
        handle.write(tail)
    watcher.set_clock(NOW, TICK)
    later = watcher.poll()
    assert later is not None
    assert later.status == "paused"
    assert abs(later.position_ms - 40_000) <= 5
    assert later.position_ms != start or start == 40_000


def test_smtc_clock_usable_requires_moving_position():
    patterns = ("cloudmusic", "netease")
    empty = MediaSnapshot(aumid="cloudmusic.exe", title="A", artist="B", album="", status="playing")
    assert smtc_clock_usable(empty, patterns) is False
    zero = MediaSnapshot(
        aumid="cloudmusic.exe",
        title="A",
        artist="B",
        album="",
        status="playing",
        position_ms=0,
        end_ms=180000,
    )
    assert smtc_clock_usable(zero, patterns) is False
    good = MediaSnapshot(
        aumid="cloudmusic.exe",
        title="A",
        artist="B",
        album="",
        status="playing",
        position_ms=1500,
        end_ms=180000,
    )
    assert smtc_clock_usable(good, patterns) is True
    other = MediaSnapshot(
        aumid="chrome.exe",
        title="A",
        artist="B",
        album="",
        status="playing",
        position_ms=1500,
        end_ms=180000,
    )
    assert smtc_clock_usable(other, patterns) is False


def test_elog_snapshot_drives_progress_and_pause_freeze():
    model = PlaybackModel()
    playing = MediaSnapshot(
        aumid="cloudmusic.exe",
        title="仗着",
        artist="陈壹千",
        album="仗着",
        genres=("NCM-1985705551",),
        status="playing",
        position_ms=30_000,
        end_ms=218_333,
        clock_reliable=True,
    )
    model.apply_snapshot(playing, 10.0)
    view = model.view(10.0, Settings())
    assert view.progress is not None
    assert abs(view.progress - 30_000 / 218_333) < 0.002
    paused = MediaSnapshot(
        aumid="cloudmusic.exe",
        title="仗着",
        artist="陈壹千",
        album="仗着",
        genres=("NCM-1985705551",),
        status="paused",
        position_ms=30_000,
        end_ms=218_333,
        clock_reliable=True,
    )
    model.apply_snapshot(paused, 11.0)
    later = model.view(40.0, Settings())
    assert later.playing is False
    assert abs((later.progress or 0) - 30_000 / 218_333) < 0.002

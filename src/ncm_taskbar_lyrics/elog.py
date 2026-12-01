from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .models import MediaSnapshot

# Byte substitution used by official Cloud Music 3.0+ cloudmusic.elog.
# Independently reimplemented from the community MIT decode table
# (netease-cloudmusic-detector / dsh-pet-qqmusic netease-elog.js).
_DECODE_TABLE = bytes(
    (
        ((high := (byte >> 4)) ^ ((byte & 0x0F) + 8) % 16) % 16 * 16
        + (byte >> 6) * 4
        + ((~high) & 3)
    )
    & 0xFF
    for byte in range(256)
)
_ENCODE_TABLE = bytes(next(src for src in range(256) if _DECODE_TABLE[src] == dst) for dst in range(256))
ENCODED_NEWLINE = _ENCODE_TABLE[0x0A]

_HEADER_RE = re.compile(
    r"^\[(\d+):(\d+):(\d{4}/\d{6}):(\d+):([A-Z]+):([\w.\-]+)\((\d+)\)\]"
    r"(?:\s+\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\])?"
)
_SEEK_RE = re.compile(r'"setPlayingPosition"\s*,\s*(-?\d+(?:\.\d+)?)')
_STATE_RE = re.compile(r'"native[^"]*state"\s*,\s*(\d+)')
_PROCESS_EXIT_RE = re.compile(r"Process\s+(\d+)\s+exited")
_SECRET_KEYS = {
    "musicurl",
    "url",
    "token",
    "cookie",
    "csrf",
    "authorization",
    "sign",
    "signature",
    "params",
    "ufs",
    "md5",
}

MAX_CARRY_BYTES = 1024 * 1024


@dataclass(frozen=True)
class ElogTrack:
    song_id: str
    title: str
    artist: str
    album: str
    duration_ms: int


@dataclass(frozen=True)
class ElogEvent:
    type: str  # set-playing, play-one, native-load, seek, status, exit
    event_time_ms: int
    pid: int = 0
    track: ElogTrack | None = None
    song_id: str = ""
    position_sec: float = 0.0
    status: int = 0
    reason: str = ""
    exited_pid: int = 0


@dataclass
class ElogState:
    song_id: str = ""
    track: ElogTrack | None = None
    pausing: bool = True
    position_sec: float = 0.0
    relative_time_ms: int = 0
    anchored: bool = False
    last_event_at_ms: int = 0
    app_pid: int = 0


def decode_elog(data: bytes) -> bytes:
    return data.translate(_DECODE_TABLE)


def encode_elog(text: str | bytes) -> bytes:
    raw = text.encode("utf-8") if isinstance(text, str) else text
    return raw.translate(_ENCODE_TABLE)


def default_elog_path() -> Path | None:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base:
        return None
    for name in ("Netease", "NetEase"):
        path = base / name / "CloudMusic" / "cloudmusic.elog"
        if path.is_file():
            return path
    return base / "Netease" / "CloudMusic" / "cloudmusic.elog"


def current_tick_ms() -> int:
    if sys.platform == "win32":
        import ctypes

        return int(ctypes.windll.kernel32.GetTickCount64())
    return int(time.monotonic() * 1000)


def current_wall_ms() -> int:
    return int(time.time() * 1000)


def parse_elog_header(
    line: str,
    *,
    now_ms: int | None = None,
    tick_ms: int | None = None,
) -> dict | None:
    match = _HEADER_RE.match(line)
    if not match:
        return None
    pid = int(match.group(1) or 0)
    ts = int(match.group(4) or 0)
    wall_ms = None
    if match.group(8):
        try:
            wall_ms = int(
                datetime.strptime(match.group(8), "%Y-%m-%d %H:%M:%S").timestamp() * 1000
            )
        except ValueError:
            wall_ms = None
    now = current_wall_ms() if now_ms is None else now_ms
    tick = current_tick_ms() if tick_ms is None else tick_ms
    event_ms = now - (tick - ts)
    if wall_ms is not None and abs(event_ms - wall_ms) > 5000:
        event_ms = wall_ms
    elif wall_ms is not None and not (event_ms and event_ms > 0):
        event_ms = wall_ms
    return {"event_time_ms": int(event_ms), "wall_ms": wall_ms, "ts": ts, "pid": pid}


def extract_json(line: str) -> dict | None:
    start = line.find("{")
    end = line.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(line[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    return _strip_secrets(payload)


def _strip_secrets(value):
    if isinstance(value, dict):
        return {
            key: _strip_secrets(item)
            for key, item in value.items()
            if str(key).lower() not in _SECRET_KEYS
        }
    if isinstance(value, list):
        return [_strip_secrets(item) for item in value]
    return value


def make_track(data: dict | None) -> ElogTrack | None:
    if not isinstance(data, dict):
        return None
    track = data.get("track") if isinstance(data.get("track"), dict) else data
    if not isinstance(track, dict):
        return None
    song_id = str(track.get("id") or data.get("songId") or data.get("trackId") or "")
    artists = track.get("artists") or track.get("ar") or []
    if isinstance(artists, list):
        artist = "/".join(
            str(part.get("name") or "") for part in artists if isinstance(part, dict)
        ).strip("/")
    else:
        artist = ""
    album = track.get("album") or track.get("al") or {}
    album_name = str(album.get("name") or "") if isinstance(album, dict) else str(album or "")
    duration = track.get("duration")
    if duration is None:
        duration = data.get("duration") or 0
    return ElogTrack(
        song_id=song_id,
        title=str(track.get("name") or ""),
        artist=artist,
        album=album_name,
        duration_ms=int(duration or 0),
    )


def parse_elog_line(
    line: str,
    *,
    now_ms: int | None = None,
    tick_ms: int | None = None,
) -> ElogEvent | None:
    header = parse_elog_header(line, now_ms=now_ms, tick_ms=tick_ms)
    if not header:
        return None
    base = {"event_time_ms": header["event_time_ms"], "pid": header["pid"]}
    if "exitApp" in line:
        return ElogEvent(type="exit", reason="app", **base)
    process_exit = _PROCESS_EXIT_RE.search(line)
    if process_exit:
        return ElogEvent(
            type="exit",
            reason="process",
            exited_pid=int(process_exit.group(1) or 0),
            **base,
        )
    if '"checkPlayPrivilege"' in line:
        track = make_track(extract_json(line))
        return ElogEvent(type="set-playing", track=track, **base) if track and track.song_id else None
    if '"playOneTrackInPlayingList"' in line:
        track = make_track(extract_json(line))
        return ElogEvent(type="play-one", track=track, **base) if track and track.song_id else None
    if '"setPlayingPosition"' in line:
        match = _SEEK_RE.search(line)
        if not match:
            return None
        return ElogEvent(type="seek", position_sec=float(match.group(1) or 0), **base)
    if '"native' in line and 'state"' in line:
        match = _STATE_RE.search(line)
        if not match:
            return None
        return ElogEvent(type="status", status=int(match.group(1)), **base)
    if '"native' in line and "load" in line and '"songId"' in line:
        # Prefer "load完成，开始播放"; still accept start-load so a later
        # completion line can correct the anchor.
        data = extract_json(line)
        song_id = str((data or {}).get("songId") or "")
        if not song_id:
            return None
        return ElogEvent(type="native-load", song_id=song_id, **base)
    return None


class ElogMachine:
    """Replay decoded elog events into a play/pause/seek clock."""

    def __init__(self) -> None:
        self.state = ElogState()

    def reset(self) -> None:
        self.state = ElogState()

    def apply(self, event: ElogEvent) -> None:
        state = self.state
        if event.type == "exit":
            if event.reason == "process" and event.exited_pid and event.exited_pid != state.app_pid:
                return
            self.reset()
            return
        if event.pid:
            state.app_pid = event.pid
        if event.type == "set-playing":
            track = event.track
            if not track or not track.song_id or track.song_id == state.song_id:
                return
            self._set_track(track, pausing=True, event_time_ms=event.event_time_ms)
            state.last_event_at_ms = event.event_time_ms
            return
        if event.type == "play-one":
            track = event.track
            if not track or not track.song_id or track.song_id == state.song_id:
                return
            self._set_track(track, pausing=False, event_time_ms=event.event_time_ms)
            state.last_event_at_ms = event.event_time_ms
            return
        if event.type == "native-load":
            if not event.song_id:
                return
            if event.song_id == state.song_id:
                pos_now = (
                    state.position_sec
                    if state.pausing
                    else (event.event_time_ms - state.relative_time_ms) / 1000
                )
                ended = (
                    state.track is not None
                    and state.track.duration_ms > 0
                    and pos_now >= state.track.duration_ms / 1000 - 0.25
                )
                if not state.pausing and (not state.anchored or ended):
                    state.relative_time_ms = event.event_time_ms
                    state.anchored = False
                return
            state.song_id = event.song_id
            state.track = ElogTrack(event.song_id, "", "", "", 0)
            state.pausing = False
            state.position_sec = 0.0
            state.relative_time_ms = event.event_time_ms
            state.anchored = False
            state.last_event_at_ms = event.event_time_ms
            return
        if event.type == "seek":
            pos = max(0.0, float(event.position_sec))
            if state.pausing:
                state.position_sec = pos
                state.relative_time_ms = 0
            else:
                state.relative_time_ms = int(event.event_time_ms - pos * 1000)
                state.position_sec = 0.0
            state.anchored = True
            state.last_event_at_ms = event.event_time_ms
            return
        if event.type == "status":
            current = (
                state.position_sec
                if state.pausing
                else max(0.0, (event.event_time_ms - state.relative_time_ms) / 1000)
            )
            pausing = event.status == 2
            state.pausing = pausing
            if pausing:
                state.position_sec = current
                state.relative_time_ms = 0
            else:
                state.relative_time_ms = int(event.event_time_ms - current * 1000)
                state.position_sec = 0.0
            state.anchored = True
            state.last_event_at_ms = event.event_time_ms

    def preload(self, events: list[ElogEvent]) -> None:
        self.reset()
        track_idx = -1
        track_ev: ElogEvent | None = None
        for index in range(len(events) - 1, -1, -1):
            event = events[index]
            if event.type in {"set-playing", "play-one"} and event.track and event.track.song_id:
                track_ev = event
                track_idx = index
                break
        if track_ev is None:
            for index in range(len(events) - 1, -1, -1):
                event = events[index]
                if event.type == "native-load" and event.song_id:
                    if _exited_after(events, index, event.pid):
                        return
                    self.state.app_pid = event.pid
                    self.state.song_id = event.song_id
                    self.state.track = ElogTrack(event.song_id, "", "", "", 0)
                    self.state.pausing = False
                    self.state.relative_time_ms = event.event_time_ms
                    self.state.last_event_at_ms = event.event_time_ms
                    return
            return
        if _exited_after(events, track_idx, track_ev.pid):
            return
        self._set_track(
            track_ev.track,
            pausing=track_ev.type == "set-playing",
            event_time_ms=track_ev.event_time_ms,
        )
        self.state.app_pid = track_ev.pid
        last_action = track_ev.event_time_ms
        pos = 0.0
        pausing = track_ev.type == "set-playing"
        saw_seek = False
        for event in events[track_idx + 1 :]:
            if event.type == "native-load" and event.song_id == self.state.song_id and not saw_seek:
                if not pausing:
                    last_action = event.event_time_ms
                    pos = 0.0
            elif event.type == "seek":
                pos = max(0.0, float(event.position_sec))
                last_action = event.event_time_ms
                saw_seek = True
            elif event.type == "status":
                if not pausing:
                    pos += max(0.0, (event.event_time_ms - last_action) / 1000)
                pausing = event.status == 2
                last_action = event.event_time_ms
        self.state.pausing = pausing
        self.state.last_event_at_ms = last_action
        if pausing:
            self.state.position_sec = pos
            self.state.relative_time_ms = 0
        else:
            self.state.relative_time_ms = int(last_action - pos * 1000)
            self.state.position_sec = 0.0
        if saw_seek or any(ev.type == "status" for ev in events[track_idx + 1 :]):
            self.state.anchored = True

    def snapshot(self, now_ms: int | None = None) -> MediaSnapshot | None:
        state = self.state
        track = state.track
        if not state.song_id and track is None:
            return None
        now = current_wall_ms() if now_ms is None else now_ms
        if state.pausing:
            position_sec = state.position_sec
        else:
            position_sec = (now - state.relative_time_ms) / 1000
        duration_ms = track.duration_ms if track else 0
        if duration_ms > 0:
            position_sec = min(position_sec, duration_ms / 1000)
        position_sec = max(0.0, position_sec)
        title = (track.title if track else "") or ""
        artist = (track.artist if track else "") or ""
        album = (track.album if track else "") or ""
        song_id = (track.song_id if track else "") or state.song_id
        if not title.strip():
            # A songId-only row is not enough for the bar; wait for track JSON.
            return None
        return MediaSnapshot(
            aumid="cloudmusic.exe",
            title=title,
            artist=artist,
            album=album,
            genres=(f"NCM-{song_id}",) if song_id else (),
            status="paused" if state.pausing else "playing",
            position_ms=int(round(position_sec * 1000)),
            end_ms=max(0, duration_ms),
            age_ms=0,
            clock_reliable=True,
        )

    def _set_track(self, track: ElogTrack | None, *, pausing: bool, event_time_ms: int) -> None:
        if track is None:
            return
        state = self.state
        state.song_id = track.song_id
        state.track = track
        state.pausing = pausing
        state.position_sec = 0.0
        state.relative_time_ms = 0 if pausing else event_time_ms
        state.anchored = False
        state.last_event_at_ms = event_time_ms


def _exited_after(events: list[ElogEvent], index: int, pid: int) -> bool:
    for event in events[index + 1 :]:
        if event.type != "exit":
            continue
        if event.reason == "app" or (event.exited_pid and event.exited_pid == pid):
            return True
    return False


def events_from_bytes(
    encoded: bytes,
    *,
    now_ms: int | None = None,
    tick_ms: int | None = None,
) -> list[ElogEvent]:
    text = decode_elog(encoded).decode("utf-8", errors="replace")
    events = []
    for line in text.split("\n"):
        event = parse_elog_line(line, now_ms=now_ms, tick_ms=tick_ms)
        if event:
            events.append(event)
    return events


class ElogWatcher:
    """Poll cloudmusic.elog, preloading once and then reading the tail."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self.machine = ElogMachine()
        self.offset = 0
        self.carry = b""
        self.loaded = False
        self.last_error = ""
        self._clock = None  # optional (now_ms, tick_ms) for tests

    def set_clock(self, now_ms: int, tick_ms: int) -> None:
        self._clock = (now_ms, tick_ms)

    def poll(self) -> MediaSnapshot | None:
        path = self.path or default_elog_path()
        if path is None or not path.is_file():
            if self.loaded:
                self.machine.reset()
            self.loaded = False
            self.offset = 0
            self.carry = b""
            self.last_error = "elog-missing"
            return None
        try:
            size = path.stat().st_size
        except OSError:
            self.last_error = "elog-missing"
            return None
        if not self.loaded or size < self.offset:
            self._preload(path)
        elif size > self.offset:
            self._read_tail(path, size)
        return self.snapshot()

    def snapshot(self, now_ms: int | None = None) -> MediaSnapshot | None:
        if now_ms is None and self._clock:
            now_ms = self._clock[0]
        return self.machine.snapshot(now_ms=now_ms)

    def _times(self) -> tuple[int | None, int | None]:
        if self._clock:
            return self._clock
        return None, None

    def _preload(self, path: Path) -> None:
        try:
            data = path.read_bytes()
        except OSError:
            self.last_error = "elog-missing"
            return
        self.offset = len(data)
        self.loaded = True
        self.last_error = ""
        last_nl = data.rfind(ENCODED_NEWLINE)
        complete = data[: last_nl + 1] if last_nl >= 0 else b""
        self.carry = data[last_nl + 1 :] if last_nl >= 0 else data
        if len(self.carry) > MAX_CARRY_BYTES:
            self.carry = self.carry[-MAX_CARRY_BYTES:]
        now_ms, tick_ms = self._times()
        events = events_from_bytes(complete, now_ms=now_ms, tick_ms=tick_ms) if complete else []
        self.machine.preload(events)

    def _read_tail(self, path: Path, size: int) -> None:
        try:
            with path.open("rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read(size - self.offset)
        except OSError as exc:
            self.last_error = str(exc)
            return
        self.offset = size
        self._ingest(chunk)

    def _ingest(self, chunk: bytes) -> None:
        joined = self.carry + chunk if self.carry else chunk
        last_nl = joined.rfind(ENCODED_NEWLINE)
        if last_nl < 0:
            self.carry = joined[-MAX_CARRY_BYTES:] if len(joined) > MAX_CARRY_BYTES else joined
            return
        complete = joined[: last_nl + 1]
        self.carry = joined[last_nl + 1 :]
        if len(self.carry) > MAX_CARRY_BYTES:
            self.carry = self.carry[-MAX_CARRY_BYTES:]
        now_ms, tick_ms = self._times()
        text = decode_elog(complete).decode("utf-8", errors="replace")
        for line in text.split("\n"):
            event = parse_elog_line(line, now_ms=now_ms, tick_ms=tick_ms)
            if event:
                self.machine.apply(event)


_watcher: ElogWatcher | None = None


def reset_elog_watcher() -> None:
    global _watcher
    _watcher = None


def read_elog_snapshot(watcher: ElogWatcher | None = None) -> MediaSnapshot | None:
    """Poll the official play log and return a snapshot, or None."""

    global _watcher
    if sys.platform != "win32" and watcher is None and _watcher is None:
        return None
    active = watcher if watcher is not None else _watcher
    if active is None:
        _watcher = ElogWatcher()
        active = _watcher
    try:
        return active.poll()
    except Exception:
        return None


def smtc_clock_usable(snapshot: MediaSnapshot | None, patterns: tuple[str, ...] = ()) -> bool:
    """True when a real SMTC session is publishing a moving, usable clock."""

    if snapshot is None:
        return False
    if patterns:
        from .textutil import source_matches

        if not source_matches(snapshot.aumid, patterns):
            return False
    return bool(snapshot.end_ms > 0 and snapshot.position_ms > 0 and snapshot.clock_reliable)

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
import time
from ctypes import wintypes
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .lrc import parse_lrc
from .models import MediaSnapshot
from .textutil import normalize

IDLE_TITLES = {
    "",
    "网易云音乐",
    "netease cloud music",
    "cloudmusic",
    "orpheus",
    "桌面歌词",
}

# A lyric file written within this many seconds may be used even before we can
# prove it belongs to the current track (typical write-at-start race).
_UNMATCHED_RECENT_S = 5.0
# When the window title just changed, only adopt a content-matched cache whose
# mtime is near that change. Older files are usually the previous song.
_SWITCH_MATCH_BEFORE_S = 10.0
_SWITCH_MATCH_AFTER_S = 20.0

_orpheus_started: dict[str, "_StartState"] = {}


@dataclass
class _LocalTrack:
    song_id: str
    title: str
    artist: str
    album: str
    duration_ms: int


@dataclass
class _StartState:
    started: float
    matched: bool
    first_seen: float
    unreliable: bool


@dataclass
class _StartGuess:
    started: float | None
    matched: bool


def reset_orpheus_clock() -> None:
    """Clear in-memory start-time state. Used by tests."""

    _orpheus_started.clear()


def read_orpheus_snapshot() -> MediaSnapshot | None:
    """Read the official NetEase desktop client's now-playing from its window.

    Cloud Music 3.x often never publishes a Windows media session, but the
    main window title stays in the form ``歌名 - 歌手`` while a track is loaded.
    """

    if sys.platform != "win32":
        return None
    raw = _orpheus_window_title()
    if raw is None or _is_idle(raw):
        return None
    title, artist = _split_title(raw)
    if not title:
        return None
    track = _match_local_track(title, artist)
    identity = f"{title}\n{artist}"
    now = time.time()
    switching = bool(_orpheus_started) and identity not in _orpheus_started
    guess = _guess_start_time(
        track,
        now=now,
        near_time=now if switching else None,
    )
    state = _orpheus_started.get(identity)
    if state is None:
        _orpheus_started.clear()
        if guess.started is not None:
            started = guess.started
            unreliable = False
        else:
            # Title just changed in this process: the song almost certainly
            # started now. Mid-session attach (first track after launch) has
            # no start signal, so do not pretend the playhead is at 0:00.
            started = now
            unreliable = not switching
        _orpheus_started[identity] = _StartState(
            started=started,
            matched=guess.matched,
            first_seen=now,
            unreliable=unreliable,
        )
        state = _orpheus_started[identity]
    elif guess.matched and guess.started is not None and not state.matched:
        state.started = guess.started
        state.matched = True
        state.unreliable = False
    started = state.started
    end_ms = track.duration_ms if track else 0
    position_ms = max(0, int((now - started) * 1000))
    if end_ms:
        position_ms = min(position_ms, end_ms)
    elapsed_ok = (now - started) < (end_ms / 1000 + 8 if end_ms else 600)
    clock_reliable = elapsed_ok and not state.unreliable
    genres = (f"NCM-{track.song_id}",) if track and track.song_id else ()
    return MediaSnapshot(
        aumid="cloudmusic.exe",
        title=title,
        artist=artist,
        album=track.album if track else "",
        genres=genres,
        status="playing",
        position_ms=position_ms,
        end_ms=end_ms,
        age_ms=0,
        clock_reliable=clock_reliable,
    )


def _is_idle(title: str) -> bool:
    return title.strip().lower() in IDLE_TITLES


def _split_title(raw: str) -> tuple[str, str]:
    text = (raw or "").strip()
    if " - " in text:
        title, artist = text.rsplit(" - ", 1)
        return title.strip(), artist.strip()
    return text, ""


def _orpheus_window_title() -> str | None:
    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = ctypes.c_void_p
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
    hwnd = int(user32.FindWindowW("OrpheusBrowserHost", None) or 0)
    if not hwnd:
        return None
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def _data_root() -> Path | None:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    for name in ("Netease", "NetEase"):
        root = base / name / "CloudMusic"
        if root.exists():
            return root
    return None


def _match_local_track(title: str, artist: str) -> _LocalTrack | None:
    root = _data_root()
    if root is None:
        return None
    path = root / "webdata" / "file" / "playingList"
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    want_title = normalize(title)
    want_artist = normalize(artist)
    for item in payload.get("list") or []:
        track = item.get("track") or item
        if not isinstance(track, dict):
            continue
        name = str(track.get("name") or "")
        artists = track.get("artists") or track.get("ar") or []
        artist_name = " / ".join(
            str(part.get("name") or "") for part in artists if isinstance(part, dict)
        )
        if normalize(name) != want_title:
            continue
        if want_artist and want_artist not in normalize(artist_name) and normalize(artist_name) not in want_artist:
            continue
        album = track.get("album") or track.get("al") or {}
        album_name = str(album.get("name") or "") if isinstance(album, dict) else ""
        return _LocalTrack(
            song_id=str(track.get("id") or item.get("trackId") or ""),
            title=name,
            artist=artist_name,
            album=album_name,
            duration_ms=int(track.get("duration") or 0),
        )
    return None


def _guess_start_time(
    track: _LocalTrack | None,
    now: float | None = None,
    near_time: float | None = None,
    temp: Path | None = None,
    reference_texts: list[str] | None = None,
) -> _StartGuess:
    """Estimate start time from the lyric cache file that belongs to this track.

    Official Cloud Music writes a Temp lyric payload when a song starts, but
    the newest file is often still the *previous* song for a second or more.
    Using that mtime makes the new track look almost finished. Prefer a file
    whose lyrics match this track; only fall back to a very recent unmatched
    write.
    """

    if temp is None:
        root = _data_root()
        if root is None:
            return _StartGuess(None, False)
        temp = root / "Temp"
    if track is None or not track.duration_ms or not temp.is_dir():
        return _StartGuess(None, False)
    now = time.time() if now is None else now
    refs = reference_texts if reference_texts is not None else _reference_texts(track)
    window = track.duration_ms / 1000 + 8
    matched: list[tuple[float, Path]] = []
    newest: tuple[float, Path] | None = None
    try:
        for item in temp.iterdir():
            if not item.is_file() or item.suffix or item.name.startswith("index"):
                continue
            try:
                mtime = item.stat().st_mtime
            except OSError:
                continue
            elapsed = now - mtime
            if not (0 <= elapsed <= window):
                continue
            if newest is None or mtime > newest[0]:
                newest = (mtime, item)
            lrc = _read_temp_lyric_text(item)
            if lrc and lyric_cache_matches_track(lrc, track.title, track.artist, refs):
                if near_time is not None:
                    delta = mtime - near_time
                    if delta < -_SWITCH_MATCH_BEFORE_S or delta > _SWITCH_MATCH_AFTER_S:
                        continue
                matched.append((mtime, item))
    except OSError:
        return _StartGuess(None, False)
    if matched:
        matched.sort(key=lambda pair: pair[0], reverse=True)
        return _StartGuess(matched[0][0], True)
    if newest is not None and (now - newest[0]) <= _UNMATCHED_RECENT_S:
        return _StartGuess(newest[0], False)
    return _StartGuess(None, False)


def _read_temp_lyric_text(path: Path) -> str:
    original, _translated = _read_temp_lyric_parts(path)
    return original


def _temp_lyric_payload(path: Path) -> dict | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _read_temp_lyric_parts(path: Path) -> tuple[str, str]:
    payload = _temp_lyric_payload(path)
    if payload is None:
        return "", ""
    return _payload_lyrics(payload)


def _payload_lyrics(payload: dict) -> tuple[str, str]:
    from .netease import parse_lyric_payload

    return parse_lyric_payload(payload)


def _payload_song_id(payload: dict) -> str | None:
    for key in ("songId", "songid", "musicId", "trackId", "id"):
        value = payload.get(key)
        if isinstance(value, bool) or value in (None, ""):
            continue
        if isinstance(value, (dict, list)):
            continue
        text = str(value).strip()
        if text.isdigit() and len(text) >= 3:
            return text
    return None


def _normalize_song_id(song_id: str | None) -> str:
    text = str(song_id or "").strip()
    if text.lower().startswith("ncm-"):
        text = text[4:].strip()
    return text


def official_temp_name(song_id: str) -> str:
    """Official Cloud Music names Temp lyric files ``md5(song_id)``."""

    return hashlib.md5(_normalize_song_id(song_id).encode("utf-8")).hexdigest()


def _iter_temp_lyric_files(temp: Path) -> Iterator[Path]:
    try:
        for item in temp.iterdir():
            if not item.is_file() or item.suffix or item.name.startswith("index"):
                continue
            yield item
    except OSError:
        return


def _lyrics_if_present(payload: dict) -> tuple[str, str] | None:
    original, translated = _payload_lyrics(payload)
    if not original.strip():
        return None
    return original, translated


def read_official_lyric_cache(
    title: str,
    artist: str = "",
    song_id: str | None = None,
    *,
    temp: Path | None = None,
    reference_texts: list[str] | None = None,
) -> tuple[str, str] | None:
    """Return official local lyrics only when the file is clearly this track.

    The newest Temp file is often still the previous song for a second or
    more, so this never falls back to the newest unmatched file. Prefer a
    filename or payload that matches ``song_id``; otherwise require a
    title/artist or lyric-line match.
    """

    if temp is None:
        root = _data_root()
        if root is None:
            return None
        temp = root / "Temp"
    if not temp.is_dir():
        return None
    wanted_id = _normalize_song_id(song_id)
    if wanted_id:
        direct = _read_direct_official_lyrics(temp, wanted_id)
        if direct is not None:
            return direct
        scanned = _scan_official_lyrics(
            temp,
            wanted_id=wanted_id,
            title="",
            artist="",
            reference_texts=None,
        )
        if scanned is not None:
            return scanned
    return _scan_official_lyrics(
        temp,
        wanted_id="",
        title=title,
        artist=artist,
        reference_texts=reference_texts,
    )


def _read_direct_official_lyrics(temp: Path, song_id: str) -> tuple[str, str] | None:
    digest = official_temp_name(song_id)
    for name in (digest, digest.upper()):
        path = temp / name
        if not path.is_file():
            continue
        payload = _temp_lyric_payload(path)
        if payload is None:
            continue
        found = _lyrics_if_present(payload)
        if found is not None:
            return found
    return None


def _scan_official_lyrics(
    temp: Path,
    *,
    wanted_id: str,
    title: str,
    artist: str,
    reference_texts: list[str] | None,
) -> tuple[str, str] | None:
    best: tuple[float, str, str] | None = None
    for item in _iter_temp_lyric_files(temp):
        payload = _temp_lyric_payload(item)
        if payload is None:
            continue
        found = _lyrics_if_present(payload)
        if found is None:
            continue
        original, translated = found
        if wanted_id:
            payload_id = _payload_song_id(payload)
            if payload_id != wanted_id:
                continue
        elif not lyric_cache_matches_track(original, title, artist, reference_texts):
            continue
        try:
            mtime = item.stat().st_mtime
        except OSError:
            mtime = 0.0
        if best is None or mtime >= best[0]:
            best = (mtime, original, translated)
    if best is None:
        return None
    return best[1], best[2]


def lyric_cache_matches_track(
    lrc: str,
    title: str,
    artist: str,
    reference_texts: list[str] | None = None,
) -> bool:
    """Return True when a Temp lyric payload is clearly this track's lyrics."""

    raw = lrc or ""
    if not raw.strip():
        return False
    if reference_texts:
        parsed, _offset = parse_lrc(raw)
        file_lines = {normalize(line.text) for line in parsed if line.text.strip()}
        refs = [normalize(text) for text in reference_texts if text and text.strip()]
        refs = [text for text in refs if text]
        overlap = sum(1 for text in refs if text in file_lines)
        needed = min(3, len(refs), len(file_lines))
        if needed and overlap >= needed:
            return True
    needle = normalize(title)
    if len(needle) >= 2 and needle in normalize(raw):
        return True
    artist_needle = normalize(artist)
    # Short/generic artist names are too weak on their own.
    if len(artist_needle) >= 4 and artist_needle in normalize(raw) and needle and needle in normalize(raw):
        return True
    return False


def _reference_texts(track: _LocalTrack) -> list[str]:
    try:
        from .store import LyricCache, track_key

        cache = LyricCache()
        document = None
        if track.song_id:
            document = cache.get(track_key(track.title, track.artist, track.song_id))
        if document is None:
            document = cache.get(track_key(track.title, track.artist))
        if document is None or not document.lines:
            return []
        return [line.text for line in document.lines if line.text.strip()]
    except Exception:
        return []

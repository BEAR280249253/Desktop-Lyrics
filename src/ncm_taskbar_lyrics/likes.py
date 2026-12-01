from __future__ import annotations

"""Read official Cloud Music like/favorite state from the local library DB.

Cloud Music 3.1.44 keeps the track ids of 「我喜欢的音乐」 in
``%LOCALAPPDATA%\\Netease\\CloudMusic\\Library\\webdb.dat``, table
``playlistTrackIds``, for the playlist id stored as ``starPlaylistId`` in
``persistentModel`` (``uniKey=async:hostResource``, ``specialType=5``).

The list is updated in place when the official thumbnail heart is toggled
(about 0.2–0.6s). ``async:hostResource`` itself can be days stale, so only
the playlist id and the ``playlistTrackIds`` row are treated as live.
Membership in that id list is the official liked state: in the list means
liked, absent means not liked.

A later client build may move this cache, or store only a partial id list.
This module never logs playlist ids, song ids, or raw database JSON.
"""

import json
import logging
import os
import sqlite3
import time
from pathlib import Path

log = logging.getLogger(__name__)

HOST_RESOURCE_KEY = "async:hostResource"
STAR_SPECIAL_TYPE = 5


def default_webdb_path() -> Path | None:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base:
        return None
    for vendor in ("Netease", "NetEase"):
        path = base / vendor / "CloudMusic" / "Library" / "webdb.dat"
        if path.is_file():
            return path
    return base / "Netease" / "CloudMusic" / "Library" / "webdb.dat"


def read_star_track_ids(path: Path | None = None) -> set[str] | None:
    """Return the official liked-song id set, or None if it cannot be read."""

    path = Path(path) if path is not None else default_webdb_path()
    if path is None or not path.is_file():
        return None
    last_error: Exception | None = None
    for _attempt in range(3):
        try:
            return _read_star_track_ids_once(path)
        except sqlite3.Error as exc:
            last_error = exc
            time.sleep(0.05)
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            last_error = exc
            break
    if last_error is not None:
        log.warning("Official like state could not be read")
    return None


def is_song_liked(song_id: str | None, *, path: Path | None = None) -> bool | None:
    """True if the song is in the official liked playlist, False if not.

    Returns None when the song id is missing or the official cache is unreadable.
    """

    if not song_id:
        return None
    ids = read_star_track_ids(path)
    if ids is None:
        return None
    return str(song_id) in ids


def star_playlist_id_from_host_resource(payload: dict) -> str | None:
    """Extract the liked-playlist id from a persistentModel hostResource object."""

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        data = payload if isinstance(payload, dict) else {}
    star = data.get("starPlaylistId") or payload.get("starPlaylistId")
    if star:
        return str(star)
    for playlist in data.get("createPlaylist") or []:
        if not isinstance(playlist, dict):
            continue
        if playlist.get("specialType") == STAR_SPECIAL_TYPE and playlist.get("id"):
            return str(playlist["id"])
    return None


def track_ids_from_playlist_row(payload: dict | list | None) -> set[str] | None:
    """Parse a ``playlistTrackIds.jsonStr`` value into a set of song ids."""

    if payload is None:
        return None
    records: list = []
    if isinstance(payload, dict):
        raw = payload.get("trackIds", payload.get("trackids"))
        if raw is None:
            return set()
        if not isinstance(raw, list):
            return None
        records = raw
    elif isinstance(payload, list):
        records = payload
    else:
        return None
    ids: set[str] = set()
    for item in records:
        if isinstance(item, dict):
            value = item.get("id") or item.get("trackId")
        else:
            value = item
        if value is not None and str(value):
            ids.add(str(value))
    return ids


class OfficialLikes:
    """Cached official like lookup. Reloads when the database file changes."""

    def __init__(self, path: Path | None = None, *, ttl_s: float = 0.15) -> None:
        self.path = Path(path) if path is not None else default_webdb_path()
        self.ttl_s = ttl_s
        self._ids: set[str] | None = None
        self._readable = False
        self._mtime: float | None = None
        self._size: int | None = None
        self._checked_at = 0.0
        self._pending: tuple[str, bool, float] | None = None

    def refresh(self, *, force: bool = False) -> None:
        path = self.path
        now = time.monotonic()
        if not force and (now - self._checked_at) < self.ttl_s and self._readable:
            return
        if path is None or not path.is_file():
            self._ids = None
            self._readable = False
            self._checked_at = now
            return
        try:
            stat = path.stat()
        except OSError:
            self._ids = None
            self._readable = False
            self._checked_at = now
            return
        if (
            not force
            and self._readable
            and self._mtime == stat.st_mtime
            and self._size == stat.st_size
            and self._ids is not None
        ):
            self._checked_at = now
            return
        ids = read_star_track_ids(path)
        self._mtime = stat.st_mtime
        self._size = stat.st_size
        self._checked_at = now
        if ids is None:
            # Keep the last good snapshot if a transient lock failed.
            if not self._readable:
                self._ids = None
            return
        self._ids = ids
        self._readable = True

    def is_liked(self, song_id: str | None, *, force: bool = False) -> bool | None:
        self.refresh(force=force)
        if not song_id:
            return None
        official = (str(song_id) in self._ids) if (self._readable and self._ids is not None) else None
        pending = self._pending
        if pending is not None:
            pid, liked, deadline = pending
            if time.monotonic() > deadline:
                self._pending = None
            elif pid == str(song_id):
                if official is not None and official == liked:
                    self._pending = None
                    return official
                return liked
        return official

    def presume(self, song_id: str | None, liked: bool, *, confirm_s: float = 2.0) -> None:
        """Optimistic update until the official file list catches up."""

        if not song_id:
            return
        self._pending = (str(song_id), bool(liked), time.monotonic() + confirm_s)


def _read_star_track_ids_once(path: Path) -> set[str] | None:
    uri = path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=0.4)
    try:
        con.execute("PRAGMA query_only=ON")
        row = con.execute(
            "SELECT jsonStr FROM persistentModel WHERE uniKey=?",
            (HOST_RESOURCE_KEY,),
        ).fetchone()
        if not row or not row[0]:
            return None
        try:
            payload = json.loads(row[0])
        except json.JSONDecodeError:
            return None
        star = star_playlist_id_from_host_resource(payload)
        if not star:
            return None
        track_row = con.execute(
            "SELECT jsonStr FROM playlistTrackIds WHERE id=?",
            (star,),
        ).fetchone()
        if not track_row or track_row[0] is None:
            return None
        try:
            body = json.loads(track_row[0])
        except json.JSONDecodeError:
            return None
        return track_ids_from_playlist_row(body)
    finally:
        con.close()

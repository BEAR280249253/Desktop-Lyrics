from __future__ import annotations

"""Locate a public album-cover URL for the current official track.

Cover art is often already stored on this machine in the official client
data (playing list / library db) and in our own lyric cache. This module
only returns http(s) image URLs; it never reads cookies or signed media
URLs, and callers must not log the returned URL.
"""

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

COVER_FIELDS = ("picUrl", "cover", "blurPicUrl", "coverImgUrl")


def default_webdb_path() -> Path | None:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base:
        return None
    for vendor in ("Netease", "NetEase"):
        path = base / vendor / "CloudMusic" / "Library" / "webdb.dat"
        if path.is_file():
            return path
    return base / "Netease" / "CloudMusic" / "Library" / "webdb.dat"


def default_playing_list_paths() -> list[Path]:
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base:
        return []
    root = None
    for vendor in ("Netease", "NetEase"):
        candidate = base / vendor / "CloudMusic" / "webdata" / "file"
        if candidate.is_dir():
            root = candidate
            break
    if root is None:
        root = base / "Netease" / "CloudMusic" / "webdata" / "file"
    return [root / name for name in ("playingList", "lastTimePlayingList", "fmPlay")]


def is_http_url(value: object) -> bool:
    return isinstance(value, str) and value.startswith(("http://", "https://"))


def sized_cover_url(url: str | None, side: int = 400) -> str | None:
    """Ask the official NetEase image CDN for a thumbnail, not the full bitmap."""

    if not is_http_url(url):
        return url
    assert url is not None
    host = url.split("/", 3)[2].lower() if "://" in url else ""
    if "music.126.net" not in host or "param=" in url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}param={int(side)}y{int(side)}"


def cover_url_from_obj(obj: Any) -> str | None:
    """Pull a public cover URL out of a track / album-like JSON object."""

    if not isinstance(obj, dict):
        return None
    for container in (obj, obj.get("album"), obj.get("track"), (obj.get("track") or {}).get("album") if isinstance(obj.get("track"), dict) else None):
        if not isinstance(container, dict):
            continue
        for field in COVER_FIELDS:
            value = container.get(field)
            if is_http_url(value):
                return str(value)
    return None


def _item_song_id(obj: Any) -> str | None:
    if not isinstance(obj, dict):
        return None
    for key in ("id", "trackId", "resourceId"):
        value = obj.get(key)
        if value is not None and str(value).strip():
            return str(value)
    track = obj.get("track")
    if isinstance(track, dict) and track.get("id") is not None:
        return str(track["id"])
    return None


def cover_url_from_playing_list(payload: Any, song_id: str) -> str | None:
    if not song_id:
        return None
    if isinstance(payload, dict):
        items = payload.get("list") or payload.get("queue") or []
    elif isinstance(payload, list):
        items = payload
    else:
        return None
    if not isinstance(items, list):
        return None
    wanted = str(song_id)
    for item in items:
        if _item_song_id(item) == wanted:
            found = cover_url_from_obj(item)
            if found:
                return found
    return None


def cover_url_from_webdb(path: Path, song_id: str) -> str | None:
    if not song_id or not path.is_file():
        return None
    wanted = str(song_id)
    uri = path.resolve().as_uri() + "?mode=ro"
    try:
        con = sqlite3.connect(uri, uri=True, timeout=0.4)
    except sqlite3.Error:
        return None
    try:
        con.execute("PRAGMA query_only=ON")
        for table in ("dbTrack", "historyTracks"):
            try:
                row = con.execute(f"SELECT jsonStr FROM {table} WHERE id=?", (wanted,)).fetchone()
            except sqlite3.Error:
                continue
            if not row or not row[0]:
                continue
            try:
                obj = json.loads(row[0])
            except json.JSONDecodeError:
                continue
            found = cover_url_from_obj(obj)
            if found:
                return found
    finally:
        con.close()
    return None


def cover_url_for_song(
    song_id: str | None,
    *,
    cached_url: str | None = None,
    playing_list_paths: list[Path] | None = None,
    webdb_path: Path | None = None,
) -> str | None:
    """Prefer a known cache URL, then official local playing-list / library data."""

    if is_http_url(cached_url):
        return str(cached_url)
    if not song_id:
        return None
    for path in playing_list_paths if playing_list_paths is not None else default_playing_list_paths():
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        found = cover_url_from_playing_list(payload, song_id)
        if found:
            return found
    webdb = webdb_path if webdb_path is not None else default_webdb_path()
    if webdb is not None:
        found = cover_url_from_webdb(webdb, song_id)
        if found:
            return found
    return None

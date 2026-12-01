from __future__ import annotations

import asyncio
import logging
import sys
from datetime import datetime, timedelta, timezone

from PySide6.QtCore import QThread, Signal

from .elog import read_elog_snapshot, smtc_clock_usable
from .models import MediaSnapshot
from .orpheus_win import read_orpheus_snapshot
from .textutil import source_matches

log = logging.getLogger(__name__)


class SmtcWorker(QThread):
    """Poll Windows system media sessions on a background thread."""

    snapshots = Signal(object)
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._stop = False
        self._thumbs: dict[str, bytes | None] = {}

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        if sys.platform != "win32":
            self.failed.emit("系统媒体会话只在 Windows 上可用")
            return
        try:
            asyncio.run(self._loop())
        except Exception as exc:  # pragma: no cover - depends on the Windows runtime
            log.exception("媒体会话线程退出")
            self.failed.emit(f"读取系统媒体会话失败：{exc}")

    async def _loop(self) -> None:
        try:
            manager_cls = _load_manager()
        except Exception:
            self.failed.emit(
                "缺少 Windows 媒体会话组件。请安装："
                "pip install winrt-Windows.Media.Control winrt-Windows.Storage.Streams"
            )
            return
        try:
            manager = await manager_cls.request_async()
        except Exception as exc:
            self.failed.emit(f"无法连接系统媒体会话：{exc}")
            return
        while not self._stop:
            try:
                items = []
                for session in list(manager.get_sessions()):
                    snap = await self._read_session(session)
                    if snap is not None:
                        items.append(snap)
                patterns = ("cloudmusic", "netease", "163music")
                if not any(smtc_clock_usable(item, patterns) for item in items):
                    elog = read_elog_snapshot()
                    if elog is not None:
                        items.append(elog)
                    else:
                        orpheus = read_orpheus_snapshot()
                        if orpheus is not None:
                            items.append(orpheus)
                self.snapshots.emit(items)
            except Exception:
                log.exception("读取媒体会话失败")
            await asyncio.sleep(0.4)

    async def _read_session(self, session) -> MediaSnapshot | None:
        props = await session.try_get_media_properties_async()
        if props is None:
            return None
        info = session.get_playback_info()
        timeline = session.get_timeline_properties()
        status = _status_name(getattr(info, "playback_status", None))
        title = str(getattr(props, "title", "") or "")
        artist = str(getattr(props, "artist", "") or "")
        key = f"{title}\n{artist}"
        if key not in self._thumbs and getattr(props, "thumbnail", None) is not None:
            self._thumbs[key] = await _thumbnail_bytes(props.thumbnail)
            if len(self._thumbs) > 8:
                self._thumbs.pop(next(iter(self._thumbs)))
        position = _duration_ms(getattr(timeline, "position", None))
        end = _duration_ms(getattr(timeline, "end_time", None))
        start = _duration_ms(getattr(timeline, "start_time", None))
        if end and start and end > start:
            end = end - start
            position = max(0, position - start)
        return MediaSnapshot(
            aumid=str(getattr(session, "source_app_user_model_id", "") or ""),
            title=title,
            artist=artist,
            album=str(getattr(props, "album_title", "") or ""),
            genres=tuple(_as_strings(getattr(props, "genres", None))),
            status=status,
            position_ms=max(0, position),
            end_ms=max(0, end),
            age_ms=_age_ms(getattr(timeline, "last_updated_time", None), status == "playing"),
            thumbnail=self._thumbs.get(key),
        )


def _load_manager():
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager,
        )

        return GlobalSystemMediaTransportControlsSessionManager
    except Exception:
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager,
        )

        return GlobalSystemMediaTransportControlsSessionManager


def _streams():
    try:
        import winrt.windows.storage.streams as streams

        return streams
    except Exception:
        import winsdk.windows.storage.streams as streams

        return streams


async def _thumbnail_bytes(thumbnail) -> bytes | None:
    if thumbnail is None:
        return None
    try:
        stream = await thumbnail.open_read_async()
        size = int(getattr(stream, "size", 0) or 0)
        if size <= 0 or size > 6_000_000:
            return None
        streams = _streams()
        reader = streams.DataReader(stream)
        loaded = await reader.load_async(size)
        count = int(loaded or size)
        data = bytearray(count)
        reader.read_bytes(data)
        return bytes(data)
    except Exception:
        log.info("读取封面缩略图失败", exc_info=True)
        return None


def _as_strings(value) -> list[str]:
    if value is None:
        return []
    try:
        return [str(item) for item in list(value)]
    except Exception:
        pass
    try:
        size = int(value.size)
        return [str(value.get_at(index)) for index in range(size)]
    except Exception:
        return []


def _status_name(status) -> str:
    if status is None:
        return "none"
    name = getattr(status, "name", None)
    if not name:
        name = str(status).split(".")[-1]
    name = str(name).lower()
    aliases = {
        "playing": "playing",
        "paused": "paused",
        "stopped": "stopped",
        "closed": "closed",
        "opened": "opened",
        "changing": "changing",
    }
    return aliases.get(name, "none")


def _duration_ms(value) -> int:
    if value is None:
        return 0
    if isinstance(value, timedelta):
        return int(value.total_seconds() * 1000)
    total = getattr(value, "total_seconds", None)
    if callable(total):
        return int(total() * 1000)
    ticks = getattr(value, "duration", None)
    if isinstance(ticks, int):
        return int(ticks / 10_000)
    if isinstance(value, int):
        return int(value / 10_000)
    return 0


def _age_ms(last_updated, playing: bool) -> int:
    if not playing or last_updated is None or not isinstance(last_updated, datetime):
        return 0
    stamp = last_updated
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    age = int((datetime.now(timezone.utc) - stamp).total_seconds() * 1000)
    if age < 0 or age > 15_000:
        return 0
    return age

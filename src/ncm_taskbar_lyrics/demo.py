from __future__ import annotations

import time

from .lrc import merge_translation, parse_lrc
from .models import LyricDocument, MediaSnapshot

_ORIGINAL = """[00:00.00]夜色落在窗台上
[00:04.20]有人把歌轻轻打开
[00:08.40]一句一句停在这里
[00:12.60]风一吹，字就换了
[00:16.80]任务栏跟着亮起来
[00:21.00]你不用抬头也能看见
"""

_TRANSLATION = """[00:00.00]灯光还留着一点蓝
[00:04.20]封面在旁边等你
[00:08.40]歌名和歌手先藏起来
[00:12.60]悬停的时候再看
[00:16.80]进度安静地走着
[00:21.00]这只是一段预览
"""

DEMO_DURATION_MS = 26_000


def demo_document() -> LyricDocument:
    lines, offset = parse_lrc(_ORIGINAL)
    from .lrc import apply_offset

    lines = apply_offset(lines, offset)
    lines = merge_translation(lines, _TRANSLATION)
    return LyricDocument(
        song_id="demo",
        title="窗台",
        artist="云栏",
        album="预览",
        cover_url=None,
        lines=lines,
    )


class DemoSource:
    def __init__(self) -> None:
        self.origin = time.monotonic()
        self.paused = False
        self._pause_pos = 0

    def position_ms(self, now: float | None = None) -> int:
        if self.paused:
            return self._pause_pos
        current = time.monotonic() if now is None else now
        elapsed = int((current - self.origin) * 1000)
        if elapsed < 0:
            return 0
        return elapsed % DEMO_DURATION_MS

    def set_paused(self, paused: bool, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        if paused and not self.paused:
            self._pause_pos = self.position_ms(current)
        elif not paused and self.paused:
            self.origin = current - self._pause_pos / 1000
        self.paused = paused

    def snapshot(self, now: float | None = None) -> MediaSnapshot:
        current = time.monotonic() if now is None else now
        return MediaSnapshot(
            aumid="cloudmusic.exe",
            title="窗台",
            artist="云栏",
            album="预览",
            genres=("NCM-demo",),
            status="paused" if self.paused else "playing",
            position_ms=self.position_ms(current),
            end_ms=DEMO_DURATION_MS,
            age_ms=0,
        )

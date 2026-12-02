from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication

from ncm_taskbar_lyrics.models import ViewModel
from ncm_taskbar_lyrics.store import Settings
from ncm_taskbar_lyrics.ui.flyout import HoverFlyout
from ncm_taskbar_lyrics.ui.flyout_layout import FLYOUT_INNER_HEIGHT, FLYOUT_INNER_WIDTH
from ncm_taskbar_lyrics.ui.lens import SHADOW_BOTTOM, SHADOW_LEFT, SHADOW_RIGHT, SHADOW_TOP


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _view(**overrides) -> ViewModel:
    data = dict(
        shown=True,
        primary="短歌词",
        title="歌名",
        artist="歌手",
        album="专辑",
        translation="translation",
        next_line="下一句",
        progress=0.4,
        playing=True,
    )
    data.update(overrides)
    return ViewModel(**data)


def test_flyout_window_stays_fixed_for_short_and_long_text():
    _app()
    settings = Settings()
    flyout = HoverFlyout(settings)
    expected = (
        FLYOUT_INNER_WIDTH + SHADOW_LEFT + SHADOW_RIGHT,
        FLYOUT_INNER_HEIGHT + SHADOW_TOP + SHADOW_BOTTOM,
    )
    short = _view()
    long = _view(
        primary="这是一句非常非常长的歌词，长到以前会把悬浮层撑得很宽" * 3,
        title="一首标题也很长的歌" * 4,
        artist="一位名字特别长的歌手以及合唱者" * 3,
        next_line="下一句同样可以很长很长很长很长很长",
        translation="",
    )
    missing = _view(primary="啊", title="", artist="", album="", next_line="", translation="", progress=None)
    sizes = []
    for view in (short, long, missing):
        flyout.set_content(view)
        sizes.append(flyout.desired_size())
        assert (flyout.width(), flyout.height()) == expected
    assert sizes[0] == sizes[1] == sizes[2] == expected
    flyout.close()

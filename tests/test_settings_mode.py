from ncm_taskbar_lyrics.playback import chip_should_show
from ncm_taskbar_lyrics.store import (
    Settings,
    dock_choice_for_ui,
    dock_uses_embed,
    floating_controls_visible,
    load_settings,
    save_settings,
)


def test_legacy_overlay_dock_still_embeds_on_windows():
    assert dock_uses_embed("taskbar", platform="win32") is True
    assert dock_uses_embed("overlay", platform="win32") is True
    assert dock_uses_embed("above", platform="win32") is True
    assert dock_uses_embed("taskbar", platform="linux") is False


def test_overlay_is_shown_as_embed_in_settings():
    assert dock_choice_for_ui("overlay") == "taskbar"
    assert dock_choice_for_ui("taskbar") == "taskbar"
    assert dock_choice_for_ui("above") == "taskbar"


def test_saved_overlay_dock_still_loads():
    settings = Settings(dock="overlay")
    settings.clamped()
    assert settings.dock == "taskbar"


def test_overlay_in_settings_json_still_embeds(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"schema_version": 1, "dock": "overlay"}', encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.dock == "taskbar"
    assert dock_uses_embed(loaded.dock, platform="win32") is True
    assert floating_controls_visible(loaded.dock) is False
    assert dock_choice_for_ui(loaded.dock) == "taskbar"


def test_floating_controls_are_retired():
    assert floating_controls_visible("above") is False
    assert floating_controls_visible("taskbar") is False
    assert floating_controls_visible("overlay") is False


def test_hide_is_not_overridden_when_embedded():
    # Previous tick() logic forced the chip to stay up whenever it was
    # embedded, even if idle/pause/intro had set view.shown=False.
    assert chip_should_show(show_bar=True, view_shown=False) is False
    assert chip_should_show(show_bar=True, view_shown=True) is True
    assert chip_should_show(show_bar=False, view_shown=True) is False


def test_hint_and_keep_choices_still_show_the_chip():
    from ncm_taskbar_lyrics.models import LyricDocument, LyricLine, MediaSnapshot
    from ncm_taskbar_lyrics.playback import PlaybackModel

    model = PlaybackModel()
    hint = model.view(0.0, Settings(idle_behavior="hint"))
    assert hint.shown is True
    assert hint.primary == "未在播放"
    assert chip_should_show(True, hint.shown) is True

    hidden_idle = model.view(0.0, Settings(idle_behavior="hide"))
    assert hidden_idle.shown is False
    assert chip_should_show(True, hidden_idle.shown) is False

    snap = MediaSnapshot(
        aumid="cloudmusic.exe",
        title="窗台",
        artist="云栏",
        album="",
        status="paused",
        position_ms=1000,
        end_ms=20000,
    )
    model.apply_snapshot(snap, 1.0)
    model.set_document(
        LyricDocument("1", "窗台", "云栏", "", None, [LyricLine(0, "一句")]),
        "ready",
    )
    kept = model.view(1.0, Settings(paused_behavior="keep"))
    assert chip_should_show(True, kept.shown) is True
    hidden_pause = model.view(1.0, Settings(paused_behavior="hide"))
    assert chip_should_show(True, hidden_pause.shown) is False

    playing = MediaSnapshot(
        aumid="cloudmusic.exe",
        title="窗台",
        artist="云栏",
        album="",
        status="playing",
        position_ms=0,
        end_ms=20000,
    )
    model.apply_snapshot(playing, 0.0)
    model.set_document(
        LyricDocument("1", "窗台", "云栏", "", None, [LyricLine(3000, "第一句")]),
        "ready",
    )
    intro = model.view(0.5, Settings(intro_display="title"))
    assert intro.primary == "窗台"
    assert chip_should_show(True, intro.shown) is True
    hidden_intro = model.view(0.5, Settings(intro_display="hide"))
    assert chip_should_show(True, hidden_intro.shown) is False


def test_settings_dialog_stays_in_embed_mode():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import pytest

    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from ncm_taskbar_lyrics.ui.settings_dialog import SettingsDialog

    app = QApplication.instance() or QApplication([])
    dialog = SettingsDialog(Settings(dock="taskbar"))
    assert not hasattr(dialog, "dock_box")
    assert dialog.settings.dock == "taskbar"
    assert dialog.hover_next.text() == "浮层里的下一句"
    assert not dialog._size_row.isHidden()
    assert not dialog._line_spacing_row.isHidden()
    assert not dialog._chip_color_row.isHidden()
    assert dialog.custom_chip_color.text() == "自定义颜色"
    assert dialog._text_color_row.isHidden()
    assert dialog.click_through.isHidden()
    assert dialog.always_translation.isHidden()
    assert dialog.drag_hint.isHidden()
    assert dialog._margin_row.isHidden()
    assert dialog._offset_y_row.isHidden()
    assert not dialog.font_box.isHidden()
    assert not dialog.width_slider.isHidden()

    leftover = Settings(dock="overlay")
    leftover.clamped()
    overlay = SettingsDialog(leftover)
    assert overlay.settings.dock == "taskbar"
    assert not overlay._size_row.isHidden()
    assert not overlay._line_spacing_row.isHidden()
    assert not overlay._chip_color_row.isHidden()
    dialog.close()
    overlay.close()

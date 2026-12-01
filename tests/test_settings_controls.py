import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget

from ncm_taskbar_lyrics.store import Settings
from ncm_taskbar_lyrics.ui.settings_dialog import SettingsDialog
from ncm_taskbar_lyrics.ui.settings_widgets import (
    SettingsComboBox,
    SettingsFontComboBox,
    SettingsSpinBox,
)


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _wheel(widget: QWidget, delta: int = 120) -> None:
    center = widget.rect().center()
    event = QWheelEvent(
        QPointF(center),
        QPointF(widget.mapToGlobal(center)),
        QPoint(0, 0),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def test_closed_combo_wheel_does_not_change_index():
    _app()
    box = SettingsComboBox()
    box.addItem("靠左", "left")
    box.addItem("居中", "center")
    box.addItem("靠右", "right")
    box.setCurrentIndex(0)
    box.show()
    assert box.isEditable() is False
    assert box.view() is not None
    assert box.view().isVisible() is False
    _wheel(box, 120)
    QApplication.processEvents()
    assert box.currentIndex() == 0
    assert box.currentData() == "left"
    box.close()


def test_combo_click_opens_a_dropdown_list():
    _app()
    box = SettingsComboBox()
    box.addItem("居中", "center")
    box.addItem("靠左", "left")
    box.addItem("靠右", "right")
    box.show()
    box.showPopup()
    QApplication.processEvents()
    view = box.view()
    assert view is not None
    assert view.isVisible() is True
    assert view.model().rowCount() == 3
    labels = [box.itemText(index) for index in range(box.count())]
    assert labels == ["居中", "靠左", "靠右"]
    box.hidePopup()
    box.close()


def test_spinbox_wheel_does_not_change_value():
    _app()
    spin = SettingsSpinBox()
    spin.setRange(-10, 10)
    spin.setValue(0)
    spin.show()
    _wheel(spin, 120)
    QApplication.processEvents()
    assert spin.value() == 0
    spin.close()


def test_settings_dialog_combos_are_dropdowns_not_line_edits():
    _app()
    dialog = SettingsDialog(Settings(dock="taskbar"))
    combos = [
        dialog.font_box,
        dialog.align_box,
        dialog.intro_box,
        dialog.idle_box,
        dialog.paused_box,
        dialog.weight_box,
        dialog.blur_box,
    ]
    for box in combos:
        assert box.isEditable() is False
        if box is dialog.font_box:
            continue
        assert box.count() >= 2
    assert isinstance(dialog.font_box, SettingsFontComboBox)
    before = dialog.align_box.currentIndex()
    _wheel(dialog.align_box, 120)
    QApplication.processEvents()
    assert dialog.align_box.currentIndex() == before
    dialog.close()

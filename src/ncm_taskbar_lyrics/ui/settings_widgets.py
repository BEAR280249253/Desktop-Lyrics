"""Settings controls that do not steal the scroll wheel."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFontComboBox, QSlider, QSpinBox, QStyleFactory


def _apply_fusion(widget) -> None:
    # Windows 11's native combo style often hides the chevron and ignores
    # QSS down-arrow rules. Fusion honours the Lens stylesheet.
    style = QStyleFactory.create("Fusion")
    if style is not None:
        widget.setStyle(style)


def popup_is_open(combo: QComboBox) -> bool:
    view = combo.view()
    return view is not None and view.isVisible()


def configure_combo(combo: QComboBox) -> None:
    _apply_fusion(combo)
    combo.setEditable(False)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    combo.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    combo.setMaxVisibleItems(16)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setCursor(Qt.CursorShape.PointingHandCursor)


class SettingsComboBox(QComboBox):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        configure_combo(self)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if popup_is_open(self):
            super().wheelEvent(event)
        else:
            event.ignore()


class SettingsFontComboBox(QFontComboBox):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        configure_combo(self)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if popup_is_open(self):
            super().wheelEvent(event)
        else:
            event.ignore()


class SettingsSpinBox(QSpinBox):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:  # noqa: N802
        # Prefer scrolling the settings page over nudging a focused spinbox.
        event.ignore()


class SettingsSlider(QSlider):
    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None) -> None:
        super().__init__(orientation, parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:  # noqa: N802
        # Prefer scrolling the settings page over nudging a slider under the cursor.
        event.ignore()

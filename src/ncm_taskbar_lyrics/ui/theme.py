from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics

_FALLBACKS = (
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "PingFang SC",
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "WenQuanYi Micro Hei",
    "Droid Sans Fallback",
    "Segoe UI",
)

_WEIGHTS = {
    "normal": QFont.Weight.Normal,
    "medium": QFont.Weight.Medium,
    "semibold": QFont.Weight.DemiBold,
}


def resolve_family(preferred: str) -> str:
    families = set(QFontDatabase.families())
    if preferred in families:
        return preferred
    for candidate in _FALLBACKS:
        if candidate in families:
            return candidate
    return preferred or "Sans Serif"


def make_font(settings, size: int | None = None, weight: str | None = None) -> QFont:
    font = QFont(resolve_family(settings.font_family))
    font.setPixelSize(int(size or settings.font_size))
    font.setWeight(_WEIGHTS.get(weight or settings.font_weight, QFont.Weight.Medium))
    if settings.letter_spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, float(settings.letter_spacing))
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


def ui_font(size: int = 13, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(resolve_family("Microsoft YaHei UI"))
    font.setPixelSize(size)
    font.setWeight(weight)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def color(value: str, alpha: float | None = None) -> QColor:
    parsed = QColor(value)
    if not parsed.isValid():
        parsed = QColor("#2A3138")
    if alpha is not None:
        parsed.setAlphaF(max(0.0, min(1.0, alpha)))
    return parsed


def metrics(font: QFont) -> QFontMetrics:
    return QFontMetrics(font)


def settings_stylesheet(template: str | None = None) -> str:
    from pathlib import Path as _Path

    assets = _Path(__file__).with_name("assets")
    check = (assets / "check.svg").resolve().as_posix()
    chevron = (assets / "chevron-down.svg").resolve().as_posix()
    return (
        (template or _SETTINGS_QSS)
        .replace("__CHECK_ICON__", check)
        .replace("__CHEVRON_ICON__", chevron)
    )


_SETTINGS_QSS = """
QDialog {
    background: #f7f8fa;
    color: #22252b;
    font-size: 14px;
}
QDialog#lensSettings {
    background: #f7f8fa;
    color: #22252b;
    font-size: 14px;
}
QScrollArea, QScrollArea > QWidget > QWidget {
    background: transparent;
    border: none;
}
QWidget#card {
    background: transparent;
    border: none;
}
QLabel#heading {
    color: #22252b;
    font-size: 22px;
    font-weight: 600;
    letter-spacing: -0.2px;
}
QLabel#lede {
    color: #6b7079;
    font-size: 14px;
}
QLabel#section {
    color: #22252b;
    font-size: 16px;
    font-weight: 600;
}
QLabel#hint {
    color: #6b7079;
    font-size: 12px;
}
QCheckBox, QRadioButton, QLabel {
    color: #22252b;
    background: transparent;
    font-size: 14px;
}
QCheckBox {
    spacing: 10px;
    min-height: 28px;
}
QCheckBox::indicator, QRadioButton::indicator {
    width: 20px;
    height: 20px;
    border-radius: 6px;
    border: 1px solid rgba(33, 53, 82, 0.16);
    background: #f7f8fa;
}
QCheckBox::indicator:hover {
    border: 1px solid #2576e8;
}
QCheckBox::indicator:checked {
    background: #2875ed;
    border: 1px solid #2875ed;
    image: url(__CHECK_ICON__);
}
QCheckBox::indicator:checked:hover {
    background: #1f68d6;
    border: 1px solid #1f68d6;
}
QLineEdit, QSpinBox {
    background: #eef2f8;
    border: 1px solid rgba(33, 53, 82, 0.10);
    border-radius: 14px;
    padding: 8px 12px;
    min-height: 24px;
    color: #22252b;
    font-size: 14px;
    selection-background-color: rgba(40, 117, 237, 0.18);
    selection-color: #22252b;
}
QComboBox, QFontComboBox {
    background: #eef2f8;
    border: 1px solid rgba(33, 53, 82, 0.10);
    border-radius: 14px;
    padding: 8px 36px 8px 12px;
    min-height: 24px;
    color: #22252b;
    font-size: 14px;
    selection-background-color: rgba(40, 117, 237, 0.18);
    selection-color: #22252b;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QFontComboBox:focus {
    border: 1px solid #2576e8;
}
QComboBox::drop-down, QFontComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 28px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow, QFontComboBox::down-arrow {
    image: url(__CHEVRON_ICON__);
    width: 12px;
    height: 12px;
}
QComboBox QAbstractItemView, QFontComboBox QAbstractItemView {
    background: #eef2f8;
    color: #22252b;
    border: 1px solid rgba(33, 53, 82, 0.10);
    border-radius: 14px;
    padding: 6px;
    outline: none;
    selection-background-color: rgba(40, 117, 237, 0.16);
    selection-color: #22252b;
}
QSpinBox::up-button, QSpinBox::down-button {
    background: transparent;
    border: none;
    width: 18px;
}
QSlider::groove:horizontal {
    height: 6px;
    background: rgba(82, 111, 136, 0.18);
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #2875ed;
    border-radius: 3px;
}
QSlider::add-page:horizontal {
    background: rgba(82, 111, 136, 0.18);
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 22px;
    height: 22px;
    margin: -8px 0;
    background: #ffffff;
    border: 1px solid rgba(33, 53, 82, 0.12);
    border-radius: 11px;
}
QSlider::handle:horizontal:hover {
    border: 1px solid #2576e8;
}
QPushButton {
    background: #eef2f8;
    border: 1px solid rgba(33, 53, 82, 0.10);
    border-radius: 22px;
    padding: 0 20px;
    min-height: 44px;
    color: #22252b;
    font-size: 14px;
}
QPushButton:hover {
    background: #e4eaf3;
}
QPushButton:pressed {
    background: #d8e0ec;
}
QPushButton#primary {
    background: #2875ed;
    color: #ffffff;
    border: none;
    padding: 0 22px;
}
QPushButton#primary:hover {
    background: #1f68d6;
}
QPushButton#primary:pressed {
    background: #1a5bbd;
}
QListWidget {
    background: #eef2f8;
    border: 1px solid rgba(33, 53, 82, 0.08);
    border-radius: 14px;
    padding: 4px;
    outline: none;
    color: #22252b;
}
QListWidget::item {
    padding: 10px 12px;
    border-radius: 14px;
    min-height: 20px;
}
QListWidget::item:selected {
    background: rgba(40, 117, 237, 0.16);
    color: #22252b;
}
QMenu {
    background: #eef2f8;
    border: 1px solid rgba(33, 53, 82, 0.10);
    border-radius: 14px;
    padding: 6px;
    color: #22252b;
}
QMenu::item {
    padding: 8px 18px;
    border-radius: 10px;
    min-height: 28px;
}
QMenu::item:selected {
    background: rgba(40, 117, 237, 0.16);
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 4px 2px 4px 0;
}
QScrollBar::handle:vertical {
    background: rgba(33, 53, 82, 0.22);
    border-radius: 4px;
    min-height: 32px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(33, 53, 82, 0.32);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    height: 0;
    background: transparent;
    border: none;
}
QScrollBar:horizontal {
    background: transparent;
    height: 8px;
    margin: 0 4px 2px 4px;
}
QScrollBar::handle:horizontal {
    background: rgba(33, 53, 82, 0.22);
    border-radius: 4px;
    min-width: 32px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    width: 0;
    background: transparent;
    border: none;
}
"""

SETTINGS_QSS = settings_stylesheet()

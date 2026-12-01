from __future__ import annotations

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon, QMenu

from .theme import ui_font


def app_icon_path() -> Path | None:
    from pathlib import Path

    path = Path(__file__).resolve().parent / "assets" / "app.ico"
    return path if path.is_file() else None


def build_icon() -> QIcon:
    from pathlib import Path

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

    ico_path = app_icon_path()
    if ico_path is not None:
        icon = QIcon(str(ico_path))
        if not icon.isNull():
            return icon

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#E7F1F8"))
    painter.setPen(QPen(QColor(255, 255, 255, 230), 2))
    painter.drawRoundedRect(3, 3, 58, 58, 16, 16)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#2A3138"))
    painter.drawRoundedRect(16, 22, 32, 3, 1, 1)
    painter.setBrush(QColor("#7E95A6"))
    painter.drawRoundedRect(20, 32, 24, 3, 1, 1)
    painter.drawRoundedRect(24, 42, 16, 3, 1, 1)
    painter.end()
    return QIcon(pixmap)


class Tray:
    def __init__(self, icon: QIcon, callbacks: dict) -> None:
        self.callbacks = callbacks
        self.icon = QSystemTrayIcon(icon)
        self.icon.setToolTip("网易云任务栏歌词")
        menu = QMenu()
        menu.setFont(ui_font(13))
        self.toggle_action = menu.addAction("隐藏歌词条")
        self.toggle_action.triggered.connect(callbacks["toggle"])
        menu.addAction("设置…", callbacks["settings"])
        menu.addAction("手动搜索歌词…", callbacks["search"])
        menu.addAction("重新匹配歌词", callbacks["rematch"])
        menu.addSeparator()
        menu.addAction("退出", callbacks["quit"])
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.icon.show()

    def set_visible(self, visible: bool) -> None:
        self.toggle_action.setText("隐藏歌词条" if visible else "显示歌词条")

    def notify(self, title: str, message: str) -> None:
        if self.icon.isVisible():
            self.icon.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 6000)

    def _activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.callbacks["settings"]()

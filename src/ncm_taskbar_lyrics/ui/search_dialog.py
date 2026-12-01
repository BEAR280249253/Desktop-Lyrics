from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..models import SongCandidate
from .theme import SETTINGS_QSS, ui_font


class SearchDialog(QDialog):
    chosen = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("手动搜索歌词")
        from .tray import build_icon

        self.setWindowIcon(build_icon())
        self.setModal(False)
        self.resize(480, 520)
        self.setStyleSheet(SETTINGS_QSS)
        self.setFont(ui_font(13))
        self._songs: list[SongCandidate] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)
        title = QLabel("手动搜索歌词")
        title.setObjectName("heading")
        title.setFont(ui_font(18))
        self.now = QLabel("正在播放")
        self.now.setObjectName("lede")
        self.now.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(self.now)

        row = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("歌名或歌手")
        self.query.returnPressed.connect(self._request)
        self.search_button = QPushButton("搜索")
        self.search_button.setObjectName("primary")
        self.search_button.clicked.connect(self._request)
        row.addWidget(self.query, 1)
        row.addWidget(self.search_button)
        layout.addLayout(row)

        self.status = QLabel("")
        self.status.setObjectName("hint")
        layout.addWidget(self.status)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self._accept())
        layout.addWidget(self.list, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        use = QPushButton("使用这首歌的歌词")
        use.setObjectName("primary")
        use.clicked.connect(self._accept)
        buttons.addWidget(use)
        layout.addLayout(buttons)
        self._on_search = None

    def showEvent(self, event) -> None:
        super().showEvent(event)
        try:
            from ..win_shell import apply_native_icon

            apply_native_icon(self)
        except Exception:
            pass

    def bind(self, on_search) -> None:
        self._on_search = on_search

    def show_for(self, title: str, artist: str) -> None:
        playing = " · ".join(part for part in (title, artist) if part) or "当前没有正在播放的歌曲"
        self.now.setText(f"正在播放：{playing}")
        if not self.query.text().strip():
            self.query.setText(" ".join(part for part in (title, artist) if part).strip())
        self.show()
        self.raise_()
        self.activateWindow()

    def show_results(self, songs: list[SongCandidate], message: str = "") -> None:
        self._songs = songs
        self.list.clear()
        if message:
            self.status.setText(message)
        elif not songs:
            self.status.setText("没有找到歌曲")
        else:
            self.status.setText(f"找到 {len(songs)} 首，双击或点按钮使用")
        for song in songs:
            minutes, seconds = divmod(max(0, song.duration_ms) // 1000, 60)
            duration = f"{minutes}:{seconds:02d}" if song.duration_ms else ""
            label = "    ".join(
                part
                for part in (song.title, song.artist, song.album, duration)
                if part
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, song.song_id)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _request(self) -> None:
        if self._on_search is None:
            return
        text = self.query.text().strip()
        if not text:
            return
        self.status.setText("正在搜索…")
        self._on_search(text)

    def _accept(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        song_id = item.data(Qt.ItemDataRole.UserRole)
        if song_id:
            self.chosen.emit(str(song_id))
            self.close()

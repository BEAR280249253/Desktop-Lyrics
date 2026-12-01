"""Save preview images of the lyric bar and the settings window.

Run from the repo root:

    python3 scripts/capture_preview.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ncm_taskbar_lyrics.demo import demo_document  # noqa: E402
from ncm_taskbar_lyrics.models import ViewModel  # noqa: E402
from ncm_taskbar_lyrics.playback import PlaybackModel  # noqa: E402
from ncm_taskbar_lyrics.store import Settings  # noqa: E402
from ncm_taskbar_lyrics.ui.bar import LyricBar  # noqa: E402
from ncm_taskbar_lyrics.ui.settings_dialog import SettingsDialog  # noqa: E402
from ncm_taskbar_lyrics.ui.theme import resolve_family  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/ncm-preview")
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    settings = Settings(font_family=resolve_family("Microsoft YaHei UI"))
    document = demo_document()
    model = PlaybackModel()
    from ncm_taskbar_lyrics.demo import DemoSource

    source = DemoSource()
    source.origin -= 9
    model.apply_snapshot(source.snapshot(), 0)
    model.set_document(document, "ready")
    view = model.view(0, settings)
    bar = LyricBar(settings)
    bar.set_view(view)
    _save_state(bar, out / "collapsed.png", reveal=0.0)
    _save_state(bar, out / "hover.png", reveal=1.0)

    idle = ViewModel(shown=True, primary="未在播放", primary_dim=True, note="等待网易云音乐")
    bar.set_view(idle)
    _save_state(bar, out / "idle.png", reveal=0.0)

    dialog = SettingsDialog(settings)
    dialog.resize(480, 680)
    dialog.show()
    app.processEvents()
    dialog.grab().save(str(out / "settings.png"))
    from PySide6.QtWidgets import QScrollArea

    area = dialog.findChild(QScrollArea)
    if area is not None and area.widget() is not None:
        area.widget().grab().save(str(out / "settings-full.png"))
        print(
            "dialog",
            dialog.width(),
            dialog.height(),
            "scroll",
            area.height(),
            "content",
            area.widget().height(),
        )
    print(f"font={settings.font_family}")
    print(f"collapsed view={view.primary!r} next={view.next_line!r}")
    for path in sorted(out.glob("*.png")):
        print(path, path.stat().st_size)


def _save_state(bar: LyricBar, path: Path, reveal: float) -> None:
    bar._reveal = reveal
    width, height = bar.desired_size()
    bar.resize(width, height)
    shot = bar.grab()
    canvas = QPixmap(shot.width() + 80, shot.height() + 80)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    gradient = QLinearGradient(0, 0, canvas.width(), canvas.height())
    gradient.setColorAt(0.0, QColor("#F7FBFE"))
    gradient.setColorAt(0.55, QColor("#D9E8F2"))
    gradient.setColorAt(1.0, QColor("#F6EADF"))
    painter.fillRect(canvas.rect(), gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(126, 168, 196, 90))
    painter.drawEllipse(30, 20, 180, 120)
    painter.setBrush(QColor(232, 196, 168, 80))
    painter.drawEllipse(canvas.width() - 220, canvas.height() - 140, 200, 120)
    painter.drawPixmap(40, 40, shot)
    painter.end()
    canvas.save(str(path))


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Capture system-backdrop flyout/settings over the real desktop, and the chip."""
from __future__ import annotations

import ctypes
import json
import sys
import time
from ctypes import wintypes
from pathlib import Path

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

OUT_DIR = Path(r"C:\Users\BEAR\Documents\ncm-taskbar-lyrics")
SETTINGS_PATH = Path.home() / "AppData" / "Roaming" / "NeteaseTaskbarLyrics" / "settings.json"
REQUIRED = {
    "dock": "taskbar",
    "horizontal_align": "left",
    "idle_behavior": "hint",
    "offset_x": 0,
    "offset_y": 0,
}

user32 = ctypes.windll.user32
user32.FindWindowW.restype = ctypes.c_void_p
user32.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowExW.restype = ctypes.c_void_p
user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetWindowTextW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


def class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def rect(hwnd: int) -> tuple[int, int, int, int] | None:
    r = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return r.left, r.top, r.right, r.bottom


def pid_of(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def read_settings() -> dict:
    if not SETTINGS_PATH.is_file():
        return {}
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))


def patch_settings() -> dict:
    data = read_settings()
    data.update(REQUIRED)
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def find_tray() -> int:
    return int(user32.FindWindowW("Shell_TrayWnd", None) or 0)


def tray_children(tray: int):
    items = []
    child = 0
    while True:
        child = int(user32.FindWindowExW(tray, child or None, None, None) or 0)
        if not child:
            break
        items.append((child, class_name(child), title(child), rect(child), pid_of(child)))
    return items


def find_start(children):
    for _hwnd, cls, text, r, _pid in children:
        if r is None:
            continue
        if cls == "Start" or text in {"开始", "Start"}:
            return r
    return None


def find_chip(children):
    for hwnd, cls, text, r, _pid in children:
        if r is None:
            continue
        if "歌词" in text or "lyric" in text.lower() or "ncm" in cls.lower():
            return hwnd, r
    return None


def sample_chip(hwnd: int, times: int = 6, delay: float = 0.28):
    samples = []
    for _ in range(times):
        r = rect(hwnd)
        if r:
            samples.append(r)
        time.sleep(delay)
    return samples


def capture_region(screen, dpr: float, physical, path: Path) -> tuple[int, int]:
    x, y, right, bottom = physical
    w, h = max(1, right - x), max(1, bottom - y)
    lx, ly = int(round(x / dpr)), int(round(y / dpr))
    lw, lh = int(round(w / dpr)), int(round(h / dpr))
    pix = screen.grabWindow(0, lx, ly, lw, lh)
    pix.save(str(path))
    return pix.width(), pix.height()


def make_cover(size: int = 200):
    from PySide6.QtCore import Qt, QRectF
    from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap

    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0.0, QColor("#90e8fa"))
    g.setColorAt(0.5, QColor("#8eb8f5"))
    g.setColorAt(1.0, QColor("#f2c4a8"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(0, 0, size, size), 28, 28)
    p.setPen(QColor("#22252b"))
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(22)
    p.setFont(font)
    p.drawText(QRectF(0, 0, size, size), int(Qt.AlignmentFlag.AlignCenter), "封面")
    p.end()
    return pix


def _expand(physical, pad: int, bounds: tuple[int, int, int, int]):
    x, y, r, b = physical
    bx, by, br, bb = bounds
    return max(bx, x - pad), max(by, y - pad), min(br, r + pad), min(bb, b + pad)


def capture_ui(out_dir: Path, dpr: float, screen) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from ncm_taskbar_lyrics.models import ViewModel
    from ncm_taskbar_lyrics.store import Settings
    from ncm_taskbar_lyrics.ui.flyout import HoverFlyout
    from ncm_taskbar_lyrics.ui.settings_dialog import SettingsDialog
    from ncm_taskbar_lyrics.win_shell import query_system_backdrop, windows_build

    app = QApplication.instance() or QApplication([])
    geo = screen.geometry()
    bounds = (
        int(geo.x() * dpr),
        int(geo.y() * dpr),
        int((geo.x() + geo.width()) * dpr),
        int((geo.y() + geo.height()) * dpr),
    )
    tray = find_tray()
    tray_r = rect(tray) if tray else None
    start_r = find_start(tray_children(tray)) if tray else None
    print("windows_build", windows_build(), "dpr", dpr, "tray", tray_r, "start", start_r)

    settings = Settings()
    settings.font_family = "Microsoft YaHei UI"
    view = ViewModel(
        shown=True,
        title="如果可以",
        artist="韦礼安",
        album="如果可以 电影原声带",
        primary="如果可以 我想和你在一起",
        translation="If I could, I would stay with you",
        next_line="走过风雨 走过崎岖",
        progress=0.46,
        note="",
    )
    flyout = HoverFlyout(settings)
    flyout.set_content(view, make_cover())
    if tray_r:
        bar_top = tray_r[1] / dpr
        if start_r:
            anchor_left = start_r[0] / dpr
            anchor_w = max(80, (start_r[2] - start_r[0]) / dpr)
        else:
            anchor_left = geo.width() * 0.35
            anchor_w = 200
        flyout.place_above(anchor_left, bar_top, int(anchor_w))
    flyout.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    flyout.show()
    flyout._fade.stop()
    flyout.setWindowOpacity(1.0)
    app.processEvents()
    time.sleep(0.35)
    app.processEvents()
    hwnd = int(flyout.winId()) if flyout.winId() else 0
    dwm = query_system_backdrop(hwnd)
    mica_on = dwm in {2, 3, 4}
    print("flyout_dwm_type", dwm, "mica_or_acrylic", mica_on, "hwnd", hwnd)
    fr = rect(hwnd)
    print("flyout_rect", fr)
    if fr and tray_r:
        region = (fr[0] - 80, fr[1] - 80, fr[2] + 80, tray_r[3])
        region = _expand(region, 0, bounds)
        size = capture_region(screen, dpr, region, out_dir / "lens-flyout.png")
        print("flyout_shot", out_dir / "lens-flyout.png", size, "region", region)
    flyout.hide()
    app.processEvents()

    dialog = SettingsDialog(settings)
    dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    if tray_r:
        dw, dh = dialog.width(), dialog.height()
        x = int((geo.width() - dw) / 2)
        y = int(tray_r[1] / dpr) - dh - 12
        if y < 20:
            y = 20
        dialog.move(x, y)
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    app.processEvents()
    time.sleep(0.45)
    app.processEvents()
    visible = bool(ctypes.windll.user32.IsWindowVisible(int(dialog.winId()) if dialog.winId() else 0))
    print("settings_visible", visible)
    hwnd = int(dialog.winId()) if dialog.winId() else 0
    dwm = query_system_backdrop(hwnd)
    mica_on = dwm in {2, 3, 4}
    print("settings_dwm_type", dwm, "mica_or_acrylic", mica_on, "hwnd", hwnd)
    sr = rect(hwnd)
    print("settings_rect", sr)
    if sr:
        region = _expand((sr[0], sr[1], sr[2], sr[3] if not tray_r else max(sr[3], tray_r[3])), 60, bounds)
        size = capture_region(screen, dpr, region, out_dir / "lens-settings.png")
        print("settings_shot", out_dir / "lens-settings.png", size, "region", region)
    dialog.close()
    app.processEvents()
    on_disk = read_settings()
    print("settings_after_dialog", {k: on_disk.get(k) for k in REQUIRED})


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    if mode in {"patch", "all"}:
        data = patch_settings()
        print("patched", {k: data.get(k) for k in REQUIRED})
        if mode == "patch":
            return

    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QGuiApplication

    app = QApplication.instance() or QApplication([])
    screen = QGuiApplication.primaryScreen()
    dpr = float(screen.devicePixelRatio())
    geo = screen.geometry()
    print("screen logical", geo.x(), geo.y(), geo.width(), geo.height(), "dpr", dpr)

    if mode in {"ui", "all"}:
        capture_ui(out_dir, dpr, screen)

    if mode in {"taskbar", "all"}:
        data = read_settings()
        print("settings_on_disk", {k: data.get(k) for k in REQUIRED})
        tray = find_tray()
        print("tray", tray, rect(tray) if tray else None)
        if not tray:
            print("NO_TRAY")
            sys.exit(2)
        children = tray_children(tray)
        for hwnd, cls, text, r, pid in children:
            print(f"child hwnd={hwnd} pid={pid} class={cls!r} title={text!r} rect={r}")
        chip = find_chip(children)
        start = find_start(children)
        if chip is None:
            print("NO_CHIP")
        else:
            hwnd, first = chip
            print("chip", hwnd, first, "title", title(hwnd), "class", class_name(hwnd))
            samples = sample_chip(hwnd)
            unique = set(samples)
            print("samples", samples)
            print("stable", len(unique) == 1, "unique", len(unique))
            if start:
                print("start", start, "chip_left_of_start", first[0] < start[0])
        r = rect(tray)
        assert r
        path = out_dir / "taskbar-embed-live.png"
        live_screen = QGuiApplication.primaryScreen()
        if live_screen is None:
            print("NO_SCREEN")
            sys.exit(3)
        size = capture_region(live_screen, float(live_screen.devicePixelRatio()), r, path)
        print("taskbar", path, size)


if __name__ == "__main__":
    main()

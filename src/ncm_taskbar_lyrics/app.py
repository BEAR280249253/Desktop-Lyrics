from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
import urllib.request

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .demo import DemoSource, demo_document
from .models import LyricDocument, MediaSnapshot
from .placement import Rect, gap_on_left_side, place_in_taskbar_gap, place_window, taskbar_from_geometries
from .netease_detect import official_netease_running
from .playback import PlaybackModel, chip_should_show, patterns_from_settings, pick_session, visible_app_should_quit
from .watcher import start_helper_process
from .smtc_win import SmtcWorker
from .store import LyricResolver, Settings, dock_uses_embed, load_settings, save_settings
from .controls import send_transport
from .covers import cover_url_for_song, sized_cover_url
from .likes import OfficialLikes
from .textutil import song_id_from_genres
from .ui.bar import SHADOW, LyricBar
from .ui.flyout import HoverFlyout
from .ui.flyout_layout import flyout_should_remain_visible
from .ui.search_dialog import SearchDialog
from .ui.settings_dialog import SettingsDialog
from .ui.tray import Tray, build_icon
from .win_shell import (
    embed_into_taskbar,
    move_in_taskbar,
    parent_hwnd,
    query_taskbar,
    apply_startup_from_settings,
    taskbar_edge_hint,
)

log = logging.getLogger(__name__)


class _FetchSignals(QObject):
    finished = Signal(int, object, object)


class _FetchJob(QRunnable):
    def __init__(self, token: int, title: str, artist: str, album: str, duration: int, song_id: str | None, force: bool, resolver: LyricResolver) -> None:
        super().__init__()
        self.signals = _FetchSignals()
        self.token = token
        self.title = title
        self.artist = artist
        self.album = album
        self.duration = duration
        self.song_id = song_id
        self.force = force
        self.resolver = resolver

    def run(self) -> None:
        document = self.resolver.resolve(
            self.title,
            self.artist,
            self.album,
            self.duration,
            self.song_id,
            force=self.force,
        )
        cover = _download(document.cover_url)
        self.signals.finished.emit(self.token, document, cover)


class _CoverSignals(QObject):
    finished = Signal(int, str, object)


class _CoverJob(QRunnable):
    def __init__(self, token: int, key: str, url: str) -> None:
        super().__init__()
        self.signals = _CoverSignals()
        self.token = token
        self.key = key
        self.url = url

    def run(self) -> None:
        self.signals.finished.emit(self.token, self.key, _download(self.url))


class Controller(QObject):
    def __init__(self, settings: Settings, *, demo: bool) -> None:
        super().__init__()
        self.settings = settings
        self.demo = demo
        self.model = PlaybackModel()
        self.preview_model = PlaybackModel()
        self.preview_source = DemoSource()
        self.demo_source = DemoSource()
        self.previewing = False
        self.resolver = LyricResolver()
        self.bar = LyricBar(settings)
        self.flyout = HoverFlyout(settings)
        self.likes = OfficialLikes()
        self.icon = build_icon()
        self.bar.setWindowIcon(self.icon)
        self._chip_hover = False
        self._flyout_hover = False
        self._embedded_hwnd = 0
        if self._use_embed():
            self.bar.set_embedded(True)
        self.token = 0
        self._cover_token = 0
        self._cover_key = ""
        self._cover_inflight = ""
        self._retries = 0
        self._retry_at = 0.0
        self._warned_idle = False
        self._warned_clock = False
        self._started = time.monotonic()
        self._netease_last_seen: float | None = None
        self._last_good = 0.0
        self._last_real: list[MediaSnapshot] = []
        self._smtc_error = ""
        self.settings_dialog: SettingsDialog | None = None
        self.search_dialog = SearchDialog()
        self.search_dialog.bind(self._search)
        self.search_dialog.chosen.connect(self._use_song)
        self.tray = Tray(
            self.icon,
            {
                "toggle": self.toggle_bar,
                "settings": self.open_settings,
                "search": self.open_search,
                "rematch": self.rematch,
                "quit": self.quit,
            },
        )
        self.bar.layout_changed.connect(self.place)
        self.bar.dragged.connect(self._remember_drag)
        self.bar.reset_offset.connect(self._reset_offset)
        self.bar.hovered.connect(self._on_bar_hover)
        self.flyout.hovered.connect(self._on_flyout_hover)
        self.flyout.command.connect(self._on_transport)
        self.flyout.pinned_changed.connect(self._on_flyout_pinned)
        self._flyout_hide = QTimer(self)
        self._flyout_hide.setSingleShot(True)
        self._flyout_hide.setInterval(320)
        self._flyout_hide.timeout.connect(self._hide_flyout_if_idle)
        self.bar.request_settings.connect(self.open_settings)
        self.bar.request_search.connect(self.open_search)
        self.bar.request_rematch.connect(self.rematch)
        self.bar.request_hide.connect(self.hide_bar)
        self.bar.request_quit.connect(self.quit)
        self.worker: SmtcWorker | None = None
        if not demo:
            self.worker = SmtcWorker()
            self.worker.snapshots.connect(self._on_snapshots)
            self.worker.failed.connect(self._on_smtc_failed)
            self.worker.start()
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        apply_startup_from_settings(settings.launch_on_startup, settings.launch_with_netease)
        if not demo and settings.launch_with_netease and not settings.launch_on_startup:
            try:
                start_helper_process()
            except Exception:
                log.exception("无法启动网易云等待助手")

    def _quit_if_netease_exited(self, now: float) -> bool:
        running = official_netease_running(now=now)
        if running:
            self._netease_last_seen = now
            missing = 0.0
        else:
            anchor = self._netease_last_seen if self._netease_last_seen is not None else self._started
            missing = now - anchor
        if not visible_app_should_quit(self.settings, running, missing_for=missing):
            return False
        log.info("网易云音乐已退出，歌词程序一起退出")
        self.quit()
        return True

    def tick(self) -> None:
        try:
            if _consume_raise_flag():
                log.info("收到二次启动请求，打开设置")
                self.open_settings()
        except Exception:
            log.exception("处理二次启动请求失败")
        now = time.monotonic()
        if self.demo:
            changed = self.model.apply_snapshot(self.demo_source.snapshot(now), now)
            if changed or self.model.document is None:
                self.model.set_document(demo_document(), "ready")
        real = self.model.view(now, self.settings)
        view = real
        if self.previewing and not real.shown:
            changed = self.preview_model.apply_snapshot(self.preview_source.snapshot(now), now)
            if changed or self.preview_model.document is None:
                self.preview_model.set_document(demo_document(), "ready")
            view = self.preview_model.view(now, self.settings)
        self._retry_if_needed(now)
        self._warn_if_needed(now)
        if not self.demo and self._quit_if_netease_exited(now):
            return
        visible = chip_should_show(self.settings.show_bar, view.shown)
        self.tray.set_visible(bool(self.settings.show_bar))
        if not visible:
            if self.bar.isVisible():
                self.bar.hide()
            self.flyout.hide()
            return
        view.liked = self.likes.is_liked(self._current_song_id())
        self.bar.set_view(view)
        self.bar.advance(0.1)
        if self.flyout.isVisible():
            self.flyout.set_content(view, self.bar.cover_pixmap())
        if not self.bar.isVisible():
            self.bar.show()
            if self._use_embed():
                self.bar.set_embedded(True)
        if not self.bar.dragging:
            self.place()
        if self.settings.flyout_pinned and self._use_embed() and not self.flyout.isVisible():
            self._show_flyout()

    def place(self) -> None:
        if self.bar.dragging:
            return
        if self._use_embed() and self._place_embedded():
            return
        width, height = self.bar.desired_size()
        taskbar = self._taskbar()
        x, y = place_window(
            taskbar,
            width,
            height,
            dock="above" if self.settings.dock == "taskbar" else self.settings.dock,
            align=self.settings.horizontal_align,
            margin=self.settings.margin,
            offset_x=self.settings.offset_x,
            offset_y=self.settings.offset_y,
            inset=SHADOW,
        )
        if self.bar.geometry().x() != x or self.bar.geometry().y() != y or self.bar.width() != width or self.bar.height() != height:
            self.bar.setGeometry(x, y, width, height)

    def _use_embed(self) -> bool:
        # "overlay" was the old floating-on-taskbar option; keep those installs
        # inside the taskbar, which is what the user asked for.
        return dock_uses_embed(self.settings.dock)

    def _place_embedded(self) -> bool:
        hwnd = int(self.bar.winId()) if self.bar.winId() else 0
        native = query_taskbar(ignore_hwnds={hwnd} if hwnd else None)
        if native is None:
            return False
        scale = native.scale or max(1.0, float(self.bar.devicePixelRatioF()))
        logical_h = max(24, int(round(native.rect.h / scale)))
        if not self.bar.embedded or self.bar.taskbar_height != logical_h:
            self.bar.set_embedded(True, logical_h)
        width, height = self.bar.desired_size()
        if not hwnd:
            hwnd = int(self.bar.winId() or 0)
        if not hwnd:
            return False
        if parent_hwnd(hwnd) != native.hwnd or self._embedded_hwnd != native.hwnd:
            embed_into_taskbar(hwnd, native.hwnd)
            self._embedded_hwnd = native.hwnd
        phys_w = max(1, int(round(width * scale)))
        phys_h = native.rect.h
        occupied = [Rect(item.x, item.y, item.w, item.h) for item in native.occupied]
        band = Rect(native.rect.x, native.rect.y, native.rect.w, native.rect.h)
        gap = gap_on_left_side(band, occupied, margin=max(6, int(round(8 * scale))))
        align = {"left": "start", "center": "center", "right": "end"}.get(self.settings.horizontal_align, "start")
        x, y = place_in_taskbar_gap(
            gap,
            phys_w,
            phys_h,
            align=align,
            offset_x=int(round(self.settings.offset_x * scale)),
        )
        move_in_taskbar(hwnd, native.hwnd, x, y, phys_w, phys_h)
        if self.flyout.isVisible():
            self._reposition_flyout()
        return True

    def _on_bar_hover(self, inside: bool) -> None:
        self._chip_hover = inside
        if inside:
            self._flyout_hide.stop()
            self._show_flyout()
        else:
            self._flyout_hide.start()

    def _on_flyout_hover(self, inside: bool) -> None:
        self._flyout_hover = inside
        if inside:
            self._flyout_hide.stop()
        else:
            self._flyout_hide.start()

    def _show_flyout(self) -> None:
        if not self._use_embed() or not self.bar.isVisible():
            return
        self.flyout.settings = self.settings
        self.flyout.set_content(self.bar.view, self.bar.cover_pixmap())
        self._reposition_flyout()
        self.flyout.show()
        self.flyout.raise_()

    def _reposition_flyout(self) -> None:
        top_left = self.bar.mapToGlobal(self.bar.rect().topLeft())
        self.flyout.place_above(top_left.x(), top_left.y(), self.bar.width())

    def _hide_flyout_if_idle(self) -> None:
        if not flyout_should_remain_visible(
            chip_visible=self.bar.isVisible(),
            pinned=bool(self.settings.flyout_pinned),
            chip_hover=self._chip_hover,
            flyout_hover=self._flyout_hover,
        ):
            self.flyout.hide()

    def _on_flyout_pinned(self, pinned: bool) -> None:
        self.settings.flyout_pinned = bool(pinned)
        save_settings(self.settings)
        if not pinned:
            self._hide_flyout_if_idle()


    def _current_song_id(self) -> str | None:
        snapshot = self.model.snapshot
        if snapshot is None:
            return None
        return song_id_from_genres(snapshot.genres)

    def _on_transport(self, action: str) -> None:
        ok = send_transport(action)
        if not ok:
            log.warning("Cloud Music command %s was not delivered", action)
            return
        if action == "like":
            song_id = self._current_song_id()
            before = self.likes.is_liked(song_id, force=True)
            if before is not None:
                self.likes.presume(song_id, not before)
            if self.bar.view is not None:
                self.bar.view.liked = self.likes.is_liked(song_id)
            if self.flyout.isVisible():
                self.flyout.set_content(self.bar.view, self.bar.cover_pixmap())

    def open_settings(self) -> None:
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self.settings)
            self.settings_dialog.changed.connect(self._settings_changed)
            self.settings_dialog.quit_requested.connect(self.quit)
            self.settings_dialog.finished.connect(lambda _result: self._close_preview())
        self.previewing = True
        self.preview_source = DemoSource()
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()
        try:
            from .win_shell import bring_window_to_front

            bring_window_to_front(self.settings_dialog)
        except Exception:
            log.exception("无法将设置窗口置于前台")
        log.info("设置窗口可见=%s", self.settings_dialog.isVisible())

    def open_search(self) -> None:
        snapshot = self.model.snapshot
        title = snapshot.title if snapshot else ""
        artist = snapshot.artist if snapshot else ""
        self.search_dialog.show_for(title, artist)

    def rematch(self) -> None:
        snapshot = self.model.snapshot
        if snapshot is None or not snapshot.has_track or self.demo:
            self.tray.notify("重新匹配", "现在没有正在播放的网易云歌曲。")
            return
        self.resolver.forget(snapshot.title, snapshot.artist, song_id_from_genres(snapshot.genres))
        self._retries = 0
        self._fetch(snapshot, force=True)

    def toggle_bar(self) -> None:
        self.settings.show_bar = not self.settings.show_bar
        save_settings(self.settings)

    def hide_bar(self) -> None:
        self.settings.show_bar = False
        save_settings(self.settings)
        self.bar.hide()
        self.flyout.hide()
        self.tray.set_visible(False)

    def quit(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.worker.wait(1500)
        save_settings(self.settings)
        QApplication.quit()

    def _settings_changed(self) -> None:
        save_settings(self.settings)
        apply_startup_from_settings(self.settings.launch_on_startup, self.settings.launch_with_netease)
        if self.settings.launch_with_netease and not self.settings.launch_on_startup:
            try:
                start_helper_process()
            except Exception:
                log.exception("无法启动网易云等待助手")
        self.bar.set_embedded(self._use_embed(), self.bar.taskbar_height)
        self.bar.apply_effects()
        self.flyout.settings = self.settings
        if not self._use_embed():
            self.flyout.hide()
            self._embedded_hwnd = 0
        if self.settings_dialog is not None:
            self.settings_dialog.sync_offsets()
        self.place()

    def _close_preview(self) -> None:
        self.previewing = False

    def _on_snapshots(self, snapshots: object) -> None:
        if isinstance(snapshots, list):
            self._last_real = snapshots
            chosen = pick_session(
                snapshots,
                only_netease=self.settings.only_netease,
                patterns=patterns_from_settings(self.settings),
            )
            now = time.monotonic()
            if chosen is None and self.model.snapshot is not None and now - self._last_good < 1.5:
                return
            if chosen is not None:
                self._last_good = now
            changed = self.model.apply_snapshot(chosen, now)
            if chosen and chosen.thumbnail:
                self.bar.set_cover_bytes(self.model.identity, chosen.thumbnail)
            if changed and chosen is not None:
                self._retries = 0
                self._fetch(chosen, force=False)

    def _on_smtc_failed(self, message: str) -> None:
        self._smtc_error = message
        log.warning(message)

    def _fetch(self, snapshot: MediaSnapshot, force: bool) -> None:
        self.token += 1
        token = self.token
        cached = None if force else self.resolver.peek(
            snapshot.title,
            snapshot.artist,
            song_id_from_genres(snapshot.genres),
        )
        if cached is not None:
            phase = "ready" if cached.has_lines else "missing"
            if cached.message.startswith("歌词暂时获取失败"):
                phase = "error"
            self.model.set_document(cached, phase)
            self._ensure_cover(snapshot)
            return
        self.model.phase = "loading"
        self._ensure_cover(snapshot)
        job = _FetchJob(
            token,
            snapshot.title,
            snapshot.artist,
            snapshot.album,
            snapshot.end_ms,
            song_id_from_genres(snapshot.genres),
            force,
            self.resolver,
        )
        job.signals.finished.connect(self._fetched)
        QThreadPool.globalInstance().start(job)

    def _fetched(self, token: int, document: object, cover: object) -> None:
        if token != self.token or not isinstance(document, LyricDocument):
            return
        if document.message.startswith("歌词暂时获取失败"):
            self.model.set_document(document, "error")
            self._retries += 1
            delay = 8 if self._retries == 1 else 20
            self._retry_at = time.monotonic() + delay
            return
        phase = "ready" if document.has_lines else "missing"
        self.model.set_document(document, phase)
        if isinstance(cover, (bytes, bytearray)) and cover:
            self.bar.set_cover_bytes(self.model.identity, bytes(cover))
        else:
            self._ensure_cover(self.model.snapshot)


    def _ensure_cover(self, snapshot: MediaSnapshot | None) -> None:
        if snapshot is None:
            return
        key = self.model.identity or snapshot.title
        if not key or self.bar.has_cover(key):
            return
        if self._cover_inflight == key:
            return
        document = self.model.document
        song_id = (document.song_id if document is not None else None) or self.model.song_id or song_id_from_genres(snapshot.genres)
        cached = document.cover_url if document is not None else None
        url = cover_url_for_song(song_id, cached_url=cached)
        if not url:
            return
        self._cover_token += 1
        self._cover_key = key
        self._cover_inflight = key
        token = self._cover_token
        job = _CoverJob(token, key, url)
        job.signals.finished.connect(self._cover_loaded)
        QThreadPool.globalInstance().start(job)

    def _cover_loaded(self, token: int, key: str, cover: object) -> None:
        if self._cover_inflight == key:
            self._cover_inflight = ""
        if token != self._cover_token or key != (self.model.identity or self._cover_key):
            return
        if isinstance(cover, (bytes, bytearray)) and cover:
            self.bar.set_cover_bytes(key, bytes(cover))
            if self.flyout.isVisible():
                self.flyout.set_content(self.bar.view, self.bar.cover_pixmap())

    def _retry_if_needed(self, now: float) -> None:
        if self.demo or self.model.phase != "error" or self.model.snapshot is None:
            return
        if self._retries > 2 or now < self._retry_at:
            return
        self._fetch(self.model.snapshot, force=True)

    def _warn_if_needed(self, now: float) -> None:
        if self.demo:
            return
        if not self._warned_idle and now - self._started > 8 and self.model.phase == "idle":
            self._warned_idle = True
            if self._smtc_error:
                self.tray.notify("还没有读到播放状态", self._smtc_error)
            else:
                self.tray.notify(
                    "还没有读到网易云音乐",
                    "请先播放一首歌。若音量浮层里也没有歌名，到网易云设置中打开系统媒体控件；"
                    "若有歌名但歌词对不齐进度，安装 BetterNCM 和 InfLink-rs。",
                )
        if (
            not self._warned_clock
            and self.model.clock.using_local_clock
            and self.model.phase == "ready"
        ):
            self._warned_clock = True
            self.tray.notify(
                "进度是估算的",
                "网易云这次没有提供走动的播放进度，歌词先按本地时间对齐。"
                "拖动进度条可能对不上。安装 InfLink-rs 后可以精确同步。",
            )

    def _search(self, keyword: str) -> None:
        class Job(QRunnable):
            def __init__(self, resolver: LyricResolver, text: str, bridge: _FetchSignals) -> None:
                super().__init__()
                self.resolver = resolver
                self.text = text
                self.bridge = bridge

            def run(self) -> None:
                try:
                    songs = self.resolver.search(self.text)
                    message = ""
                except Exception as exc:
                    songs = []
                    message = f"搜索失败：{exc}"
                self.bridge.finished.emit(0, songs, message)

        if not hasattr(self, "_search_bridge"):
            self._search_bridge = _FetchSignals()
            self._search_bridge.finished.connect(self._search_finished)
        QThreadPool.globalInstance().start(Job(self.resolver, keyword, self._search_bridge))

    def _search_finished(self, _token: int, songs: object, message: object) -> None:
        self.search_dialog.show_results(list(songs or []), str(message or ""))

    def _use_song(self, song_id: str) -> None:
        snapshot = self.model.snapshot
        if snapshot is None or not snapshot.has_track:
            self.tray.notify("还没有歌曲", "先播放一首歌，再选择要使用的歌词。")
            return
        self.resolver.remember(snapshot.title, snapshot.artist, song_id)
        self._retries = 0
        self._fetch(snapshot, force=True)

    def _remember_drag(self) -> None:
        width, height = self.bar.width(), self.bar.height()
        taskbar = self._taskbar()
        natural_x, natural_y = place_window(
            taskbar,
            width,
            height,
            dock=self.settings.dock,
            align=self.settings.horizontal_align,
            margin=self.settings.margin,
            offset_x=0,
            offset_y=0,
            inset=SHADOW,
        )
        self.settings.offset_x = self.bar.x() - natural_x
        self.settings.offset_y = self.bar.y() - natural_y
        self.settings.clamped()
        save_settings(self.settings)
        if self.settings_dialog is not None:
            self.settings_dialog.sync_offsets()

    def _reset_offset(self) -> None:
        self.settings.offset_x = 0
        self.settings.offset_y = 0
        save_settings(self.settings)
        if self.settings_dialog is not None:
            self.settings_dialog.sync_offsets()
        self.place()

    def _taskbar(self):
        screen = self.bar.screen() if self.bar.isVisible() else None
        if screen is None:
            center = self.bar.geometry().center()
            screen = QApplication.screenAt(center)
        if screen is None:
            screen = QApplication.primaryScreen()
        geometry = screen.geometry()
        available = screen.availableGeometry()
        return taskbar_from_geometries(
            Rect(geometry.x(), geometry.y(), geometry.width(), geometry.height()),
            Rect(available.x(), available.y(), available.width(), available.height()),
            taskbar_edge_hint(),
        )


def _download(url: str | None) -> bytes | None:
    if not url or not url.startswith("http"):
        return None
    target = sized_cover_url(url) or url
    request = urllib.request.Request(
        target,
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://music.163.com/"},
    )
    # A system HTTP proxy on top of an already-tunneled NIC can add seconds
    # of delay per image. Try a direct connection first, then the default
    # proxy setup, and never log the URL.
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=3) as response:
            data = response.read(4_000_000)
    except Exception:
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                data = response.read(4_000_000)
        except Exception:
            return None
    return data if len(data) > 32 else None



BEACON_TITLE = "NeteaseTaskbarLyricsInstance"
WM_RAISE = 0x0400 + 77
RAISE_EVENT_NAME = "Local\\NeteaseTaskbarLyricsRaise"
WAIT_OBJECT_0 = 0
EVENT_MODIFY_STATE = 0x0002
SYNCHRONIZE = 0x00100000


def _kernel32():
    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.wintypes.BOOL, ctypes.wintypes.BOOL, ctypes.wintypes.LPCWSTR]
    dll.CreateEventW.restype = ctypes.c_void_p
    dll.OpenEventW.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL, ctypes.wintypes.LPCWSTR]
    dll.OpenEventW.restype = ctypes.c_void_p
    dll.SetEvent.argtypes = [ctypes.c_void_p]
    dll.SetEvent.restype = ctypes.wintypes.BOOL
    dll.ResetEvent.argtypes = [ctypes.c_void_p]
    dll.ResetEvent.restype = ctypes.wintypes.BOOL
    dll.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.wintypes.DWORD]
    dll.WaitForSingleObject.restype = ctypes.wintypes.DWORD
    dll.CloseHandle.argtypes = [ctypes.c_void_p]
    dll.CloseHandle.restype = ctypes.wintypes.BOOL
    return dll


def _as_handle(value) -> int:
    if value is None:
        return 0
    if isinstance(value, ctypes.c_void_p):
        return int(value.value or 0)
    return int(value)


def _raise_flag_path():
    from .store import config_dir

    return config_dir() / "raise.flag"


def _clear_raise_flag() -> None:
    try:
        _raise_flag_path().unlink(missing_ok=True)
    except OSError:
        pass


def _signal_raise_flag() -> bool:
    try:
        _raise_flag_path().write_text(str(time.time()), encoding="utf-8")
        return True
    except OSError:
        return False


def _consume_raise_flag() -> bool:
    path = _raise_flag_path()
    if not path.is_file():
        return False
    try:
        path.unlink()
    except OSError:
        return False
    return True


def _create_raise_event():
    if sys.platform != "win32":
        return 0
    k32 = _kernel32()
    handle = _as_handle(k32.CreateEventW(None, True, False, RAISE_EVENT_NAME))
    if not handle:
        logging.getLogger(__name__).warning("无法创建实例事件：%s", ctypes.get_last_error())
        return handle
    # Discard a leftover signaled state if this opened an existing named event.
    try:
        k32.ResetEvent(handle)
    except Exception:
        pass
    logging.getLogger(__name__).info("实例事件已就绪")
    return handle


def _signal_raise_event() -> bool:
    if sys.platform != "win32":
        return False
    k32 = _kernel32()
    handle = _as_handle(k32.OpenEventW(EVENT_MODIFY_STATE | SYNCHRONIZE, False, RAISE_EVENT_NAME))
    if not handle:
        return False
    try:
        return bool(k32.SetEvent(handle))
    finally:
        k32.CloseHandle(handle)


def _consume_raise_event(handle: int) -> bool:
    if not handle:
        return False
    k32 = _kernel32()
    if int(k32.WaitForSingleObject(handle, 0)) != WAIT_OBJECT_0:
        return False
    k32.ResetEvent(handle)
    return True


class InstanceBeacon:
    """Hidden Win32 window so a second launch can raise the running app."""

    def __init__(self, raise_event: int = 0) -> None:
        self._raise_event = raise_event
        self.hwnd = 0
        if sys.platform != "win32":
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_size_t,
            ctypes.c_ssize_t,
        )

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", ctypes.c_uint),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", ctypes.c_void_p),
                ("hIcon", ctypes.c_void_p),
                ("hCursor", ctypes.c_void_p),
                ("hbrBackground", ctypes.c_void_p),
                ("lpszMenuName", ctypes.wintypes.LPCWSTR),
                ("lpszClassName", ctypes.wintypes.LPCWSTR),
            ]

        def _wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_RAISE:
                try:
                    if self._raise_event:
                        _kernel32().SetEvent(self._raise_event)
                except Exception:
                    pass
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc = WNDPROC(_wndproc)
        self._wc = WNDCLASSW()
        self._wc.lpfnWndProc = self._wndproc
        self._wc.hInstance = kernel32.GetModuleHandleW(None)
        self._wc.lpszClassName = BEACON_TITLE
        if not user32.RegisterClassW(ctypes.byref(self._wc)):
            err = ctypes.get_last_error()
            if int(err) not in {0, 1410}:
                logging.getLogger(__name__).warning("无法注册实例窗口类：%s", err)
        user32.CreateWindowExW.argtypes = [
            ctypes.c_ulong,
            ctypes.wintypes.LPCWSTR,
            ctypes.wintypes.LPCWSTR,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        user32.CreateWindowExW.restype = ctypes.c_void_p
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000
        WS_POPUP = 0x80000000
        self.hwnd = int(
            user32.CreateWindowExW(
                WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                BEACON_TITLE,
                BEACON_TITLE,
                WS_POPUP,
                0,
                0,
                1,
                1,
                None,
                None,
                self._wc.hInstance,
                None,
            )
            or 0
        )
        if not self.hwnd:
            logging.getLogger(__name__).warning("无法创建实例窗口：%s", ctypes.get_last_error())
            return
        user32.SetWindowTextW(self.hwnd, BEACON_TITLE)
        user32.ShowWindow(self.hwnd, 0)
        logging.getLogger(__name__).info("实例窗口已就绪")


def _find_running_beacon() -> int:
    if sys.platform != "win32":
        return 0
    try:
        user32 = ctypes.windll.user32
        user32.FindWindowW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.LPCWSTR]
        user32.FindWindowW.restype = ctypes.c_void_p
        hwnd = int(user32.FindWindowW(BEACON_TITLE, None) or 0)
        if not hwnd:
            hwnd = int(user32.FindWindowW(None, BEACON_TITLE) or 0)
        return hwnd
    except Exception:
        return 0


def _ping_running_beacon(hwnd: int) -> bool:
    if not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            from .win_shell import allow_set_foreground

            allow_set_foreground(int(pid.value))
        return bool(user32.PostMessageW(hwnd, WM_RAISE, 0, 0))
    except Exception:
        return False


def _notify_running_instance(pid_path) -> bool:
    hwnd = _find_running_beacon()
    signaled = _signal_raise_event()
    if not hwnd and not signaled:
        return False
    _signal_raise_flag()
    if hwnd:
        _ping_running_beacon(hwnd)
    _allow_existing_foreground(pid_path)
    time.sleep(0.4)
    return True



def _ensure_windows_gui() -> None:
    """Don't inherit an offscreen Qt platform from a parent tool shell."""
    if sys.platform != "win32":
        return
    platform = os.environ.get("QT_QPA_PLATFORM", "").strip().lower()
    if platform in {"offscreen", "minimal", "null"}:
        os.environ["QT_QPA_PLATFORM"] = "windows"


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(prog="ncm-taskbar-lyrics", description="网易云音乐任务栏歌词")
    parser.add_argument("--demo", action="store_true", help="播放一段内置预览，不读取系统媒体会话")
    parser.add_argument("--settings", action="store_true", help="启动后直接打开设置")
    args = parser.parse_args(argv)
    _ensure_windows_gui()

    try:
        from .win_shell import set_app_user_model_id

        set_app_user_model_id()
    except Exception:
        pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication([sys.argv[0]])
    app.setApplicationName("网易云任务栏歌词")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(build_icon())
    _configure_logging()
    if not _claim_instance(app):
        try:
            from .watcher import clear_visible_app_starting

            clear_visible_app_starting(only_pid=os.getpid())
        except Exception:
            pass
        return
    from .store import config_dir
    import logging

    logging.getLogger(__name__).info("网易云任务栏歌词已启动")
    settings_path = config_dir() / "settings.json"
    settings_existed = settings_path.is_file()
    settings = load_settings(settings_path)
    if not settings_existed:
        save_settings(settings, settings_path)
    controller = Controller(settings, demo=args.demo)
    app.aboutToQuit.connect(lambda: save_settings(settings))
    if args.settings:
        controller.open_settings()
    # Keep the controller alive for the lifetime of the process.
    app._controller = controller  # type: ignore[attr-defined]
    if sys.platform == "win32":
        try:
            app._instance_beacon = InstanceBeacon(int(getattr(app, "_raise_event", 0) or 0))  # type: ignore[attr-defined]
        except Exception:
            logging.getLogger(__name__).exception("无法创建实例窗口")
    raise SystemExit(app.exec())


def _claim_instance(app: QApplication) -> bool:
    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    from .store import config_dir

    name = "ncm-taskbar-lyrics"
    pid_path = config_dir() / "instance.pid"
    if _notify_running_instance(pid_path):
        logging.getLogger(__name__).info("已通知正在运行的实例打开设置")
        return False
    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(400):
        _allow_existing_foreground(pid_path)
        _signal_raise_event()
        socket.write(b"raise\n")
        socket.flush()
        socket.waitForBytesWritten(400)
        # Stay alive until the running instance accepts the connection.
        # Exiting immediately can drop the request before it is processed.
        socket.waitForDisconnected(1200)
        logging.getLogger(__name__).info("已通知正在运行的实例打开设置")
        return False
    server = QLocalServer()
    QLocalServer.removeServer(name)
    if not server.listen(name):
        return False
    _clear_raise_flag()
    raise_event = _create_raise_event()
    app._raise_event = raise_event  # type: ignore[attr-defined]

    def raise_existing() -> None:
        pending = False
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            if conn is not None:
                conn.disconnectFromServer()
                pending = True
        if _consume_raise_event(raise_event) or _consume_raise_flag():
            pending = True
        if not pending:
            return
        controller = getattr(app, "_controller", None)
        if controller is None:
            return
        try:
            logging.getLogger(__name__).info("收到二次启动请求，打开设置")
            controller.open_settings()
        except Exception:
            logging.getLogger(__name__).exception("无法打开已在运行的设置窗口")

    def watch_raise_event() -> None:
        if not raise_event:
            return
        k32 = _kernel32()
        while True:
            rc = int(k32.WaitForSingleObject(raise_event, 0xFFFFFFFF))
            if rc != WAIT_OBJECT_0:
                logging.getLogger(__name__).warning("实例事件等待结束：%s", rc)
                break
            k32.ResetEvent(raise_event)
            QTimer.singleShot(0, raise_existing)

    server.newConnection.connect(raise_existing)
    poll = QTimer(app)
    poll.setInterval(150)
    poll.timeout.connect(raise_existing)
    poll.start()
    watcher = threading.Thread(target=watch_raise_event, name="NcmRaiseWatch", daemon=True)
    watcher.start()
    app._instance_server = server  # type: ignore[attr-defined]
    app._instance_poll = poll  # type: ignore[attr-defined]
    app._raise_watch = watcher  # type: ignore[attr-defined]
    try:
        pid_path.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    try:
        from .watcher import clear_visible_app_starting

        clear_visible_app_starting()
    except Exception:
        pass
    return True


def _allow_existing_foreground(pid_path) -> None:
    try:
        from .win_shell import allow_set_foreground

        allow_set_foreground(int(pid_path.read_text(encoding="utf-8").strip()))
    except Exception:
        pass


def _configure_logging() -> None:
    from .store import config_dir

    path = config_dir() / "lyrics.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(path, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


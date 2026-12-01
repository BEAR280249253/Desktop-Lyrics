from __future__ import annotations

"""Invoke official Cloud Music thumbnail-toolbar commands without a plugin.

Cloud Music 3.1.44 registers ITaskbarList3 thumbnail buttons on a hidden
window of class ``icon`` (same process as ``OrpheusBrowserHost``). Clicks
arrive as ``WM_COMMAND`` with ``HIWORD(wParam) = THBN_CLICKED`` (0x1800)
and ``LOWORD(wParam)`` equal to the button id:

    0 previous, 1 play/pause, 2 next, 3 like/favorite

A later client build may change the host class or the ids. Favorite has no
standard media-key equivalent, so media keys are only a fallback for the
three transport actions, and only when the official host window is missing.
"""

import ctypes
import logging
import sys
from ctypes import wintypes
from typing import Callable, Iterable

log = logging.getLogger(__name__)

ACTION_PREV = "prev"
ACTION_PLAY_PAUSE = "play_pause"
ACTION_NEXT = "next"
ACTION_LIKE = "like"

ACTIONS = (ACTION_PREV, ACTION_PLAY_PAUSE, ACTION_NEXT, ACTION_LIKE)

# Official 3.1.44 thumbnail button ids, in left-to-right order.
THUMB_BUTTON_IDS: dict[str, int] = {
    ACTION_PREV: 0,
    ACTION_PLAY_PAUSE: 1,
    ACTION_NEXT: 2,
    ACTION_LIKE: 3,
}

CONTROL_ACTIONS = (ACTION_PREV, ACTION_PLAY_PAUSE, ACTION_NEXT, ACTION_LIKE)
CONTROL_SIZE = 36
CONTROL_GAP = 16


def control_row_rects(
    inner_left: float,
    inner_right: float,
    top: float,
    *,
    size: int = CONTROL_SIZE,
    gap: int = CONTROL_GAP,
    actions: tuple[str, ...] = CONTROL_ACTIONS,
) -> dict[str, tuple[float, float, float, float]]:
    """Return centered (x, y, w, h) boxes for the official-style control row."""

    count = len(actions)
    total = count * size + max(0, count - 1) * gap
    start = (inner_left + inner_right - total) / 2
    boxes: dict[str, tuple[float, float, float, float]] = {}
    for index, action in enumerate(actions):
        boxes[action] = (start + index * (size + gap), top, float(size), float(size))
    return boxes


WM_COMMAND = 0x0111
THBN_CLICKED = 0x1800
ORPHEUS_CLASS = "OrpheusBrowserHost"
THUMB_HOST_CLASS = "icon"
PROCESS_NAME = "cloudmusic.exe"

VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002

MEDIA_KEY_FOR: dict[str, int] = {
    ACTION_PREV: VK_MEDIA_PREV_TRACK,
    ACTION_PLAY_PAUSE: VK_MEDIA_PLAY_PAUSE,
    ACTION_NEXT: VK_MEDIA_NEXT_TRACK,
}

_cached_hwnd = 0

def thumb_command_wparam(button_id: int) -> int:
    """Pack ``HIWORD=THBN_CLICKED``, ``LOWORD=button_id`` for ``WM_COMMAND``."""

    return ((THBN_CLICKED & 0xFFFF) << 16) | (int(button_id) & 0xFFFF)

def action_button_id(action: str) -> int | None:
    return THUMB_BUTTON_IDS.get(action)

def uses_media_key_fallback(action: str, host_found: bool) -> bool:
    """Media keys cover prev/play/next only, and only if the host is missing."""

    return (not host_found) and action in MEDIA_KEY_FOR

class LikeMemory:
    """Best-effort in-process like state.

    Official analytics log ``action_type=like`` for both like and unlike, and
    no reliable local liked-playlist file was found, so the first click on a
    song is treated as "like" when the previous state is unknown.
    """

    def __init__(self) -> None:
        self._state: dict[str, bool] = {}

    def get(self, song_id: str | None) -> bool | None:
        if not song_id:
            return None
        return self._state.get(song_id)

    def set(self, song_id: str | None, liked: bool) -> None:
        if song_id:
            self._state[song_id] = bool(liked)

    def toggle(self, song_id: str | None) -> bool | None:
        if not song_id:
            return None
        current = self._state.get(song_id, False)
        liked = not current
        self._state[song_id] = liked
        return liked

    def clear(self) -> None:
        self._state.clear()

def send_transport(action: str, *, post: Callable[..., bool] | None = None) -> bool:
    """Send one official thumbnail command. Returns True if a message was posted.

    ``post`` is an injectable hook for tests. On Windows the default posts
    ``WM_COMMAND`` to the official ``icon`` host, then falls back to a media
    key for prev/play/next if that host cannot be found.
    """

    button_id = action_button_id(action)
    if button_id is None:
        return False
    if post is not None:
        return bool(post(action, button_id))
    if sys.platform != "win32":
        return False
    hwnd = find_thumb_host()
    if hwnd:
        return _post_thumb_command(hwnd, button_id)
    if uses_media_key_fallback(action, host_found=False):
        return _send_media_key(MEDIA_KEY_FOR[action])
    return False

def find_thumb_host() -> int:
    """Return the official thumbnail-toolbar HWND, or 0 if it is not running."""

    global _cached_hwnd
    if sys.platform != "win32":
        return 0
    if _cached_hwnd and _is_thumb_host(_cached_hwnd):
        return _cached_hwnd
    pids = set(_cloudmusic_pids())
    if not pids:
        _cached_hwnd = 0
        return 0
    hwnds = list(_enum_class_windows(THUMB_HOST_CLASS, pids))
    hwnd = hwnds[0] if hwnds else 0
    _cached_hwnd = hwnd
    return hwnd

def reset_thumb_host_cache() -> None:
    global _cached_hwnd
    _cached_hwnd = 0

def _post_thumb_command(hwnd: int, button_id: int) -> bool:
    user32 = ctypes.windll.user32
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL
    ok = bool(
        user32.PostMessageW(
            wintypes.HWND(hwnd),
            WM_COMMAND,
            wintypes.WPARAM(thumb_command_wparam(button_id)),
            wintypes.LPARAM(0),
        )
    )
    if not ok:
        log.warning("Cloud Music thumbnail command %s was not posted", button_id)
    return ok

def _send_media_key(vk: int) -> bool:
    user32 = ctypes.windll.user32
    user32.keybd_event.argtypes = [
        wintypes.BYTE,
        wintypes.BYTE,
        wintypes.DWORD,
        wintypes.ULONG_PTR,
    ]
    flags = KEYEVENTF_EXTENDEDKEY
    user32.keybd_event(vk & 0xFF, 0, flags, 0)
    user32.keybd_event(vk & 0xFF, 0, flags | KEYEVENTF_KEYUP, 0)
    return True

def _cloudmusic_pids() -> list[int]:
    pids: list[int] = []
    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = ctypes.c_void_p
    orpheus = int(user32.FindWindowW(ORPHEUS_CLASS, None) or 0)
    if orpheus:
        pid = _window_pid(orpheus)
        if pid:
            pids.append(pid)
    for pid in _process_ids_named(PROCESS_NAME):
        if pid not in pids:
            pids.append(pid)
    return pids

def _window_pid(hwnd: int) -> int:
    user32 = ctypes.windll.user32
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return int(pid.value)

def _class_name(hwnd: int) -> str:
    user32 = ctypes.windll.user32
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
    return buf.value

def _is_window(hwnd: int) -> bool:
    user32 = ctypes.windll.user32
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    return bool(user32.IsWindow(wintypes.HWND(hwnd)))

def _is_thumb_host(hwnd: int) -> bool:
    if not hwnd or not _is_window(hwnd):
        return False
    if _class_name(hwnd) != THUMB_HOST_CLASS:
        return False
    return _window_pid(hwnd) in set(_cloudmusic_pids())

def _enum_class_windows(class_name: str, pids: Iterable[int]) -> list[int]:
    wanted = set(pids)
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):  # type: ignore[no-untyped-def]
        handle = int(hwnd)
        try:
            if _class_name(handle) == class_name and _window_pid(handle) in wanted:
                found.append(handle)
        except Exception:
            return True
        return True

    user32 = ctypes.windll.user32
    user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.EnumWindows(callback, 0)
    return found

def _process_ids_named(name: str) -> list[int]:
    kernel32 = ctypes.windll.kernel32
    TH32CS_SNAPPROCESS = 0x00000002

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or int(snap) == -1:
        return []
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    pids: list[int] = []
    try:
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        target = name.lower()
        while ok:
            if (entry.szExeFile or "").lower() == target:
                pids.append(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return pids

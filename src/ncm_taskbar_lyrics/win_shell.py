from __future__ import annotations

import ctypes
import os
import sys
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path, PureWindowsPath

STARTUP_LINK_NAME = "任务栏歌词.lnk"
RUN_VALUE_NAME = "NeteaseTaskbarLyrics"


def startup_entry_wanted(launch_on_startup: bool, launch_with_netease: bool) -> bool:
    """Either startup option needs a logon entry so the helper or app starts at login."""

    return bool(launch_on_startup or launch_with_netease)


def startup_mode(launch_on_startup: bool, launch_with_netease: bool) -> str | None:
    """Which logon shortcut to install: the visible app, the silent helper, or none.

    Immediate logon start wins when both options are on.
    """

    if launch_on_startup:
        return "app"
    if launch_with_netease:
        return "watch"
    return None


def startup_folder(appdata: str | os.PathLike[str] | None = None) -> Path:
    root = appdata or os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(root) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def startup_link_path(appdata: str | os.PathLike[str] | None = None) -> Path:
    return startup_folder(appdata) / STARTUP_LINK_NAME


def _looks_windows_path(text: str) -> bool:
    return "\\" in text or (len(text) >= 2 and text[1] == ":")


def _path_parts(path: Path) -> tuple[str, ...]:
    text = str(path)
    if _looks_windows_path(text):
        return PureWindowsPath(text).parts
    return path.parts


def project_root(executable: str | os.PathLike[str] | None = None) -> Path:
    """Repo or install folder used as the shortcut working directory."""

    text = str(executable or sys.executable)
    if _looks_windows_path(text) and os.name != "nt":
        exe = Path(text)
    else:
        exe = Path(text).resolve()
    parts = _path_parts(exe)
    if len(parts) >= 4 and parts[-2].lower() == "scripts" and parts[-3].lower() == ".venv":
        root_parts = parts[:-3]
        if _looks_windows_path(text):
            return Path(str(PureWindowsPath(*root_parts)))
        return Path(*root_parts)
    if getattr(sys, "frozen", False):
        return exe.parent
    here = Path(__file__).resolve()
    # src/ncm_taskbar_lyrics/win_shell.py -> repo root
    if here.parent.name == "ncm_taskbar_lyrics" and here.parents[1].name == "src":
        return here.parents[2]
    return Path.cwd()


def _icon_path() -> Path | None:
    try:
        from .ui.tray import app_icon_path

        found = app_icon_path()
        return Path(found) if found else None
    except Exception:
        return None


def launch_command_parts(
    executable: str | os.PathLike[str] | None = None,
    *,
    mode: str = "app",
) -> tuple[str, str, str, str | None]:
    """Return (target, arguments, working_directory, icon_path).

    ``mode="watch"`` starts the silent helper that waits for official Cloud Music.
    """

    watch = mode == "watch"
    if getattr(sys, "frozen", False):
        target = str(Path(executable or sys.executable).resolve())
        workdir = str(Path(target).parent)
        icon = _icon_path()
        return target, "--watch" if watch else "", workdir, str(icon) if icon else target

    python = Path(executable or sys.executable).resolve()
    if python.name.lower() == "python.exe":
        pythonw = python.with_name("pythonw.exe")
        if pythonw.is_file():
            python = pythonw
    workdir = project_root(python)
    icon = _icon_path()
    arguments = "-m ncm_taskbar_lyrics --watch" if watch else "-m ncm_taskbar_lyrics"
    return str(python), arguments, str(workdir), str(icon) if icon else None


def startup_command() -> str:
    target, arguments, _workdir, _icon = launch_command_parts()
    if arguments:
        return f'"{target}" {arguments}'
    return f'"{target}"'


def sync_startup_entry(
    enabled: bool,
    *,
    link_path: Path | None = None,
    target: str | os.PathLike[str] | None = None,
    arguments: str | None = None,
    working_directory: str | os.PathLike[str] | None = None,
    icon_path: str | os.PathLike[str] | None = None,
    write_link: Callable[..., None] | None = None,
    remove_run_value: Callable[[], None] | None = None,
) -> Path:
    """Install or remove the Startup-folder shortcut.

    A leftover HKCU Run value is always removed so the app cannot start twice.
    """

    path = Path(link_path) if link_path is not None else startup_link_path()
    remove = remove_run_value or _remove_run_value
    if enabled:
        if target is None or arguments is None or working_directory is None:
            auto_target, auto_args, auto_cwd, auto_icon = launch_command_parts()
            target = auto_target if target is None else target
            arguments = auto_args if arguments is None else arguments
            working_directory = auto_cwd if working_directory is None else working_directory
            if icon_path is None:
                icon_path = auto_icon
        writer = write_link or write_startup_shortcut
        path.parent.mkdir(parents=True, exist_ok=True)
        writer(
            path,
            Path(target),
            str(arguments),
            Path(working_directory),
            Path(icon_path) if icon_path else None,
        )
    elif path.is_file() or path.is_symlink():
        path.unlink()
    try:
        remove()
    except Exception:
        pass
    return path


def set_launch_on_startup(enabled: bool) -> None:
    """Back-compat wrapper: install or remove the logon shortcut."""

    sync_startup_entry(bool(enabled))


def apply_startup_from_settings(
    launch_on_startup: bool,
    launch_with_netease: bool,
    **kwargs,
) -> Path:
    """Install the logon shortcut for the visible app or the silent helper."""

    mode = startup_mode(launch_on_startup, launch_with_netease)
    if mode is None:
        return sync_startup_entry(False, **kwargs)
    target, arguments, workdir, icon = launch_command_parts(mode=mode)
    kwargs.setdefault("target", target)
    kwargs.setdefault("arguments", arguments)
    kwargs.setdefault("working_directory", workdir)
    if icon and "icon_path" not in kwargs:
        kwargs["icon_path"] = icon
    return sync_startup_entry(True, **kwargs)


def write_startup_shortcut(
    path: Path,
    target: Path,
    arguments: str,
    working_directory: Path,
    icon_path: Path | None,
) -> None:
    if sys.platform != "win32":
        raise OSError("startup shortcuts can only be written on Windows")
    try:
        _write_shortcut_com(path, target, arguments, working_directory, icon_path)
        return
    except Exception:
        _write_shortcut_powershell(path, target, arguments, working_directory, icon_path)


def _write_shortcut_com(
    path: Path,
    target: Path,
    arguments: str,
    working_directory: Path,
    icon_path: Path | None,
) -> None:
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", ctypes.c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

        @classmethod
        def from_str(cls, value: str) -> "GUID":
            parsed = uuid.UUID(value)
            item = cls()
            item.Data1 = parsed.time_low
            item.Data2 = parsed.time_mid
            item.Data3 = parsed.time_hi_version
            item.Data4[:] = parsed.bytes[8:]
            return item

    def vtbl(obj, index, *argtypes, restype=ctypes.HRESULT):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        func = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(table[index])
        return lambda *args: _check(func(obj, *args), restype)

    def _check(result, restype):
        if restype is ctypes.HRESULT and result not in (0, 1):
            raise OSError(f"COM shortcut call failed: 0x{result & 0xFFFFFFFF:08X}")
        return result

    CLSCTX_INPROC_SERVER = 0x1
    ole32 = ctypes.windll.ole32
    hr_init = ole32.CoInitialize(None)
    initialized = hr_init in (0, 1)
    psl = ctypes.c_void_p()
    ppf = ctypes.c_void_p()
    try:
        clsid = GUID.from_str("00021401-0000-0000-C000-000000000046")
        iid_link = GUID.from_str("000214F9-0000-0000-C000-000000000046")
        iid_persist = GUID.from_str("0000010b-0000-0000-C000-000000000046")
        hr = ole32.CoCreateInstance(
            ctypes.byref(clsid),
            None,
            CLSCTX_INPROC_SERVER,
            ctypes.byref(iid_link),
            ctypes.byref(psl),
        )
        _check(hr, ctypes.HRESULT)
        set_working_directory = vtbl(psl, 9, ctypes.c_wchar_p)
        set_arguments = vtbl(psl, 11, ctypes.c_wchar_p)
        set_show_cmd = vtbl(psl, 15, ctypes.c_int)
        set_icon_location = vtbl(psl, 17, ctypes.c_wchar_p, ctypes.c_int)
        set_path = vtbl(psl, 20, ctypes.c_wchar_p)
        query_interface = vtbl(psl, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))
        release_link = vtbl(psl, 2, restype=ctypes.c_ulong)
        set_path(str(target))
        set_arguments(arguments or "")
        set_working_directory(str(working_directory))
        set_show_cmd(1)
        if icon_path is not None:
            set_icon_location(str(icon_path), 0)
        query_interface(ctypes.byref(iid_persist), ctypes.byref(ppf))
        save = vtbl(ppf, 6, ctypes.c_wchar_p, ctypes.c_int)
        release_persist = vtbl(ppf, 2, restype=ctypes.c_ulong)
        save(str(path), 1)
        release_persist()
        ppf.value = None
        release_link()
        psl.value = None
    finally:
        if ppf.value:
            vtbl(ppf, 2, restype=ctypes.c_ulong)()
        if psl.value:
            vtbl(psl, 2, restype=ctypes.c_ulong)()
        if initialized and hr_init == 0:
            ole32.CoUninitialize()


def _write_shortcut_powershell(
    path: Path,
    target: Path,
    arguments: str,
    working_directory: Path,
    icon_path: Path | None,
) -> None:
    import subprocess

    def q(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    lines = [
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(%s)" % q(str(path)),
        "$s.TargetPath = %s" % q(str(target)),
        "$s.Arguments = %s" % q(arguments or ""),
        "$s.WorkingDirectory = %s" % q(str(working_directory)),
        "$s.WindowStyle = 1",
    ]
    if icon_path is not None:
        lines.append("$s.IconLocation = %s" % q(str(icon_path)))
    lines.append("$s.Save()")
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-STA", "-Command", "; ".join(lines)],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0 or not path.is_file():
        detail = (completed.stderr or completed.stdout or "").strip()
        raise OSError(detail or "failed to write startup shortcut")


def _remove_run_value() -> None:
    if sys.platform != "win32":
        return
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            try:
                winreg.DeleteValue(key, RUN_VALUE_NAME)
            except FileNotFoundError:
                pass
    except OSError:
        pass


APP_USER_MODEL_ID = "BEAR.NeteaseTaskbarLyrics"
_hicon_small = 0
_hicon_big = 0


def allow_set_foreground(pid: int) -> None:
    """Let an existing process take the foreground after this process was clicked."""

    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(int(pid))
    except Exception:
        pass


def bring_window_to_front(widget) -> None:
    """Force a Qt window past Windows focus-stealing prevention."""

    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def set_app_user_model_id(app_id: str = APP_USER_MODEL_ID) -> None:
    """Keep this process off the generic pythonw taskbar icon group."""

    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(str(app_id))
    except Exception:
        pass


def apply_native_icon(widget, ico_path: str | None = None) -> None:
    """Put the app icon on a window's title bar and taskbar button."""

    if sys.platform != "win32":
        return
    try:
        from pathlib import Path

        path = ico_path
        if not path:
            from .ui.tray import app_icon_path

            found = app_icon_path()
            path = str(found) if found else ""
        if not path or not Path(path).is_file():
            return
        hwnd = int(widget.winId())
        if not hwnd:
            return
        global _hicon_small, _hicon_big
        user32 = ctypes.windll.user32
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        SM_CXICON = 11
        SM_CYICON = 12
        SM_CXSMICON = 49
        SM_CYSMICON = 50
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = ctypes.c_void_p
        if not _hicon_small:
            cx = int(user32.GetSystemMetrics(SM_CXSMICON) or 16)
            cy = int(user32.GetSystemMetrics(SM_CYSMICON) or 16)
            _hicon_small = user32.LoadImageW(None, path, IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
        if not _hicon_big:
            cx = int(user32.GetSystemMetrics(SM_CXICON) or 32)
            cy = int(user32.GetSystemMetrics(SM_CYICON) or 32)
            _hicon_big = user32.LoadImageW(None, path, IMAGE_ICON, cx, cy, LR_LOADFROMFILE)
        user32.SendMessageW.argtypes = [
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.c_size_t,
            ctypes.c_void_p,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t
        if _hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, _hicon_small)
        if _hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, _hicon_big)
    except Exception:
        pass


def taskbar_edge_hint() -> str | None:
    """Ask the shell which edge the primary taskbar uses.

    Thickness and position still come from Qt's work area, which stays in
    logical pixels. This hint only matters when the taskbar is auto-hidden
    and the work area no longer shows an inset.
    """

    if sys.platform != "win32":
        return None
    try:
        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        class APPBARDATA(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", ctypes.c_void_p),
                ("uCallbackMessage", wintypes.UINT),
                ("uEdge", wintypes.UINT),
                ("rc", RECT),
                ("lParam", ctypes.c_ssize_t),
            ]

        data = APPBARDATA()
        data.cbSize = ctypes.sizeof(data)
        shell32 = ctypes.windll.shell32
        shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(APPBARDATA)]
        shell32.SHAppBarMessage.restype = ctypes.c_size_t
        if not shell32.SHAppBarMessage(5, ctypes.byref(data)):
            return None
        return {0: "left", 1: "top", 2: "right", 3: "bottom"}.get(int(data.uEdge))
    except Exception:
        return None


def apply_window_effects(
    hwnd: int,
    *,
    click_through: bool,
    blur: str,
    tint_hex: str,
    opacity: float,
) -> None:
    if sys.platform != "win32" or not hwnd:
        return
    try:
        _set_exstyle(hwnd, click_through)
    except Exception:
        pass
    try:
        if blur == "solid":
            _set_backdrop(hwnd, 1)
            return
        if blur == "mica":
            _set_backdrop(hwnd, 2)
            return
        _set_backdrop(hwnd, 3)
        _set_acrylic(hwnd, tint_hex, opacity)
    except Exception:
        return


def _set_exstyle(hwnd: int, click_through: bool) -> None:
    user32 = ctypes.windll.user32
    GWL_EXSTYLE = -20
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_TOOLWINDOW = 0x00000080
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        get_long = user32.GetWindowLongPtrW
        set_long = user32.SetWindowLongPtrW
        get_long.restype = ctypes.c_ssize_t
        set_long.restype = ctypes.c_ssize_t
        get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
        set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    else:
        get_long = user32.GetWindowLongW
        set_long = user32.SetWindowLongW
        get_long.restype = ctypes.c_long
        set_long.restype = ctypes.c_long
        get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
        set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    style = get_long(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
    style |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    if click_through:
        style |= WS_EX_TRANSPARENT
    else:
        style &= ~WS_EX_TRANSPARENT
    set_long(ctypes.c_void_p(hwnd), GWL_EXSTYLE, style)


def _set_backdrop(hwnd: int, kind: int) -> None:
    dwmapi = ctypes.windll.dwmapi
    dwmapi.DwmSetWindowAttribute.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_uint,
    ]
    dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    value = ctypes.c_int(kind)
    # 33 = DWMWA_WINDOW_CORNER_PREFERENCE, 2 = DWMWCP_ROUND
    corner = ctypes.c_int(2)
    dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 33, ctypes.byref(corner), ctypes.sizeof(corner))
    # 38 = DWMWA_SYSTEMBACKDROP_TYPE
    dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 38, ctypes.byref(value), ctypes.sizeof(value))


def _set_acrylic(hwnd: int, tint_hex: str, opacity: float) -> None:
    class ACCENT_POLICY(ctypes.Structure):
        _fields_ = [
            ("AccentState", ctypes.c_int),
            ("AccentFlags", ctypes.c_int),
            ("GradientColor", ctypes.c_uint),
            ("AnimationId", ctypes.c_int),
        ]

    class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
        _fields_ = [
            ("Attribute", ctypes.c_int),
            ("Data", ctypes.c_void_p),
            ("SizeOfData", ctypes.c_size_t),
        ]

    accent = ACCENT_POLICY()
    accent.AccentState = 4  # ACCENT_ENABLE_ACRYLICBLURBEHIND
    accent.AccentFlags = 2
    accent.GradientColor = _abgr(tint_hex, opacity)
    data = WINDOWCOMPOSITIONATTRIBDATA()
    data.Attribute = 19  # WCA_ACCENT_POLICY
    data.SizeOfData = ctypes.sizeof(accent)
    data.Data = ctypes.addressof(accent)
    function = ctypes.windll.user32.SetWindowCompositionAttribute
    function.argtypes = [ctypes.c_void_p, ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA)]
    function.restype = ctypes.c_int
    function(ctypes.c_void_p(hwnd), ctypes.byref(data))


def _abgr(hex_color: str, opacity: float) -> int:
    color = hex_color.lstrip("#")
    if len(color) != 6:
        color = "E7F1F8"
    red = int(color[0:2], 16)
    green = int(color[2:4], 16)
    blue = int(color[4:6], 16)
    alpha = max(0, min(255, int(opacity * 255)))
    return (alpha << 24) | (blue << 16) | (green << 8) | red




# DWMWA_SYSTEMBACKDROP_TYPE / corner preference (Windows 11).
DWMSBT_AUTO = 0
DWMSBT_NONE = 1
DWMSBT_MAINWINDOW = 2  # Mica
DWMSBT_TRANSIENTWINDOW = 3  # Acrylic, intended for popups
DWMSBT_TABBEDWINDOW = 4  # Mica Alt
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWA_MICA_EFFECT = 1029  # early Windows 11 22000
DWMWCP_DEFAULT = 0
DWMWCP_DONOTROUND = 1
DWMWCP_ROUND = 2
DWMWCP_ROUNDSMALL = 3


def windows_build() -> int:
    if sys.platform != "win32":
        return 0
    try:
        return int(sys.getwindowsversion().build)
    except Exception:
        return 0


def supports_system_backdrop() -> bool:
    """True when DWMWA_SYSTEMBACKDROP_TYPE is expected to work (Win11)."""
    return windows_build() >= 22000


def query_system_backdrop(hwnd: int) -> int | None:
    """Return the current DWMWA_SYSTEMBACKDROP_TYPE, or None if unavailable."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmGetWindowAttribute.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint,
            ctypes.c_void_p,
            ctypes.c_uint,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        value = ctypes.c_int(0)
        hr = dwmapi.DwmGetWindowAttribute(
            ctypes.c_void_p(hwnd),
            DWMWA_SYSTEMBACKDROP_TYPE,
            ctypes.byref(value),
            ctypes.sizeof(value),
        )
        if hr != 0:
            return None
        return int(value.value)
    except Exception:
        return None


def apply_system_backdrop(
    hwnd: int,
    *,
    prefer: str = "mica",
    corners: str = "round",
    dark: bool = False,
    tint_hex: str = "#EEF2F8",
    tint_opacity: float = 0.45,
) -> str:
    """Apply a cheap DWM system backdrop (no desktop-capture loop).

    Tries Mica first when prefer="mica" (Win11), then the official Acrylic
    transient backdrop, then the older SetWindowCompositionAttribute acrylic
    used on Windows 10. Returns "mica", "acrylic", "composition-acrylic",
    or "none". Does not change WS_EX_TOOLWINDOW / WS_EX_NOACTIVATE, so it is
    safe for a normal settings dialog.
    """
    if sys.platform != "win32" or not hwnd:
        return "none"
    prefer = (prefer or "mica").lower()
    try:
        _set_dark_mode(hwnd, dark)
    except Exception:
        pass
    try:
        _set_corners(hwnd, corners)
    except Exception:
        pass
    try:
        _extend_frame(hwnd)
    except Exception:
        pass
    try:
        _frame_changed(hwnd)
    except Exception:
        pass

    kinds: list[tuple[str, int]] = []
    if prefer == "acrylic":
        kinds = [("acrylic", DWMSBT_TRANSIENTWINDOW), ("mica", DWMSBT_MAINWINDOW)]
    else:
        kinds = [("mica", DWMSBT_MAINWINDOW), ("acrylic", DWMSBT_TRANSIENTWINDOW)]

    if supports_system_backdrop():
        for name, value in kinds:
            try:
                if _set_dwm_int(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, value):
                    got = query_system_backdrop(hwnd)
                    if got == value:
                        return name
            except Exception:
                continue
        # Early Win11: undocumented mica switch.
        try:
            if _set_dwm_int(hwnd, DWMWA_MICA_EFFECT, 1):
                return "mica"
        except Exception:
            pass

    try:
        _set_acrylic(hwnd, tint_hex, tint_opacity)
        return "composition-acrylic"
    except Exception:
        return "none"


def _dwmapi():
    dwmapi = ctypes.windll.dwmapi
    dwmapi.DwmSetWindowAttribute.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_uint,
    ]
    dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    return dwmapi


def _set_dwm_int(hwnd: int, attribute: int, value: int) -> bool:
    dwmapi = _dwmapi()
    data = ctypes.c_int(value)
    hr = dwmapi.DwmSetWindowAttribute(
        ctypes.c_void_p(hwnd),
        attribute,
        ctypes.byref(data),
        ctypes.sizeof(data),
    )
    return hr == 0


def _set_dark_mode(hwnd: int, dark: bool) -> None:
    flag = 1 if dark else 0
    # 20 is current; 19 existed on earlier builds.
    _set_dwm_int(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, flag)
    _set_dwm_int(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE_OLD, flag)


def _set_corners(hwnd: int, corners: str) -> None:
    mapping = {
        "round": DWMWCP_ROUND,
        "small": DWMWCP_ROUNDSMALL,
        "none": DWMWCP_DONOTROUND,
        "default": DWMWCP_DEFAULT,
    }
    _set_dwm_int(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, mapping.get(corners, DWMWCP_ROUND))


def clear_window_effects(hwnd: int) -> None:
    """Remove DWM backdrop, rounded corners, acrylic, and click-through."""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        _set_exstyle(hwnd, False)
    except Exception:
        pass
    try:
        _set_dwm_int(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_DONOTROUND)
        _set_dwm_int(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_NONE)
        _set_dwm_int(hwnd, DWMWA_MICA_EFFECT, 0)
    except Exception:
        pass
    try:
        _disable_acrylic(hwnd)
    except Exception:
        return


def _disable_acrylic(hwnd: int) -> None:
    class ACCENT_POLICY(ctypes.Structure):
        _fields_ = [
            ("AccentState", ctypes.c_int),
            ("AccentFlags", ctypes.c_int),
            ("GradientColor", ctypes.c_uint),
            ("AnimationId", ctypes.c_int),
        ]

    class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
        _fields_ = [
            ("Attribute", ctypes.c_int),
            ("Data", ctypes.c_void_p),
            ("SizeOfData", ctypes.c_size_t),
        ]

    accent = ACCENT_POLICY()
    accent.AccentState = 0  # ACCENT_DISABLED
    data = WINDOWCOMPOSITIONATTRIBDATA()
    data.Attribute = 19  # WCA_ACCENT_POLICY
    data.SizeOfData = ctypes.sizeof(accent)
    data.Data = ctypes.addressof(accent)
    function = ctypes.windll.user32.SetWindowCompositionAttribute
    function.argtypes = [ctypes.c_void_p, ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA)]
    function.restype = ctypes.c_int
    function(ctypes.c_void_p(hwnd), ctypes.byref(data))


def apply_rounded_region(hwnd: int, width: int, height: int, radius: int, scale: float) -> bool:
    """Clip the HWND to a rounded rect in physical pixels so DWM Mica follows 34px corners."""
    if sys.platform != "win32" or not hwnd or width <= 0 or height <= 0:
        return False
    try:
        gdi32 = ctypes.windll.gdi32
        user32 = ctypes.windll.user32
        gdi32.CreateRoundRectRgn.argtypes = [
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int
        ]
        gdi32.CreateRoundRectRgn.restype = ctypes.c_void_p
        user32.SetWindowRgn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        user32.SetWindowRgn.restype = ctypes.c_int
        scale = scale if scale and scale > 0 else 1.0
        phys_w = max(1, int(round(width * scale)))
        phys_h = max(1, int(round(height * scale)))
        diameter = max(2, int(round(radius * 2 * scale)))
        region = gdi32.CreateRoundRectRgn(0, 0, phys_w + 1, phys_h + 1, diameter, diameter)
        if not region:
            return False
        return bool(user32.SetWindowRgn(ctypes.c_void_p(hwnd), region, 1))
    except Exception:
        return False


def _frame_changed(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOZORDER = 0x0004
    SWP_FRAMECHANGED = 0x0020
    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint,
    ]
    user32.SetWindowPos(
        ctypes.c_void_p(hwnd),
        None,
        0, 0, 0, 0,
        SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_FRAMECHANGED,
    )


def _extend_frame(hwnd: int) -> None:
    class MARGINS(ctypes.Structure):
        _fields_ = [
            ("cxLeftWidth", ctypes.c_int),
            ("cxRightWidth", ctypes.c_int),
            ("cyTopHeight", ctypes.c_int),
            ("cyBottomHeight", ctypes.c_int),
        ]

    dwmapi = ctypes.windll.dwmapi
    dwmapi.DwmExtendFrameIntoClientArea.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    dwmapi.DwmExtendFrameIntoClientArea.restype = ctypes.c_long
    margins = MARGINS(-1, -1, -1, -1)
    dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(margins))


from dataclasses import dataclass, field


@dataclass
class NativeRect:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h


@dataclass
class NativeTaskbar:
    hwnd: int
    rect: NativeRect
    scale: float
    occupied: list[NativeRect] = field(default_factory=list)


def system_uses_light_theme() -> bool:
    if sys.platform != "win32":
        return True
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _typ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return int(value) == 1
    except Exception:
        return True


def query_taskbar(ignore_hwnds: set[int] | list[int] | None = None) -> NativeTaskbar | None:
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    find_window = user32.FindWindowW
    find_window.restype = ctypes.c_void_p
    hwnd = find_window("Shell_TrayWnd", None)
    if not hwnd:
        return None
    rect = _window_rect(hwnd)
    if rect is None:
        return None
    ignored = {int(item) for item in (ignore_hwnds or []) if item}
    occupied: list[NativeRect] = []
    for child in _iter_children(hwnd):
        if int(child) in ignored:
            continue
        child_rect = _window_rect(child)
        if child_rect is None or child_rect.w <= 0 or child_rect.h <= 0:
            continue
        # The Win11 XAML island often covers the entire taskbar; skip it
        # so the real Start, icons, and tray still define the free gaps.
        if child_rect.w >= int(rect.w * 0.9):
            continue
        occupied.append(child_rect)
    return NativeTaskbar(hwnd=int(hwnd), rect=rect, scale=_window_scale(hwnd), occupied=occupied)


def embed_into_taskbar(child_hwnd: int, taskbar_hwnd: int) -> bool:
    if sys.platform != "win32" or not child_hwnd or not taskbar_hwnd:
        return False
    user32 = ctypes.windll.user32
    user32.SetParent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.SetParent.restype = ctypes.c_void_p
    user32.SetParent(child_hwnd, taskbar_hwnd)
    _tune_embedded_styles(child_hwnd)
    return True


def parent_hwnd(child_hwnd: int) -> int:
    if sys.platform != "win32" or not child_hwnd:
        return 0
    user32 = ctypes.windll.user32
    user32.GetParent.argtypes = [ctypes.c_void_p]
    user32.GetParent.restype = ctypes.c_void_p
    return int(user32.GetParent(child_hwnd) or 0)


def move_in_taskbar(child_hwnd: int, taskbar_hwnd: int, screen_x: int, screen_y: int, width: int, height: int) -> None:
    if sys.platform != "win32" or not child_hwnd or not taskbar_hwnd:
        return
    user32 = ctypes.windll.user32

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    point = POINT(screen_x, screen_y)
    user32.MapWindowPoints.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
    user32.MapWindowPoints(None, taskbar_hwnd, ctypes.byref(point), 1)
    HWND_TOP = 0
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040
    SWP_FRAMECHANGED = 0x0020
    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint,
    ]
    flags = SWP_NOACTIVATE | SWP_SHOWWINDOW
    current = _window_rect(child_hwnd)
    if current is not None and current.w == int(width) and current.h == int(height):
        # Same size: still map because current.x/y are screen coords, point is parent-client.
        # Skip the move entirely when screen dest is unchanged to avoid flicker.
        dest_x, dest_y = screen_x, screen_y
        if current.x == dest_x and current.y == dest_y:
            return
    user32.SetWindowPos(
        child_hwnd,
        HWND_TOP,
        int(point.x),
        int(point.y),
        int(width),
        int(height),
        flags,
    )


def _iter_children(parent: int):
    user32 = ctypes.windll.user32
    user32.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = ctypes.c_void_p
    child = 0
    seen: set[int] = set()
    while True:
        child = int(user32.FindWindowExW(parent, child or None, None, None) or 0)
        if not child or child in seen:
            break
        seen.add(child)
        yield child


def _find_child(parent: int, class_name: str) -> int:

    user32 = ctypes.windll.user32
    user32.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = ctypes.c_void_p
    return int(user32.FindWindowExW(parent, None, class_name, None) or 0)


def _window_rect(hwnd: int) -> NativeRect | None:
    if not hwnd:
        return None
    user32 = ctypes.windll.user32

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    rect = RECT()
    if not user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rect)):
        return None
    return NativeRect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)


def _window_scale(hwnd: int) -> float:
    try:
        ctypes.windll.user32.GetDpiForWindow.argtypes = [ctypes.c_void_p]
        ctypes.windll.user32.GetDpiForWindow.restype = ctypes.c_uint
        dpi = int(ctypes.windll.user32.GetDpiForWindow(hwnd) or 96)
        return max(1.0, dpi / 96.0)
    except Exception:
        return 1.0


def _tune_embedded_styles(hwnd: int) -> None:
    user32 = ctypes.windll.user32
    GWL_STYLE = -16
    GWL_EXSTYLE = -20
    WS_CAPTION = 0x00C00000
    WS_THICKFRAME = 0x00040000
    WS_POPUP = 0x80000000
    WS_CHILD = 0x40000000
    WS_CLIPSIBLINGS = 0x04000000
    WS_EX_LAYERED = 0x00080000
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_NOACTIVATE = 0x08000000
    WS_EX_APPWINDOW = 0x00040000
    get_long = user32.GetWindowLongPtrW
    set_long = user32.SetWindowLongPtrW
    get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
    get_long.restype = ctypes.c_ssize_t
    set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    set_long.restype = ctypes.c_ssize_t
    style = get_long(hwnd, GWL_STYLE)
    style = (style | WS_CHILD | WS_CLIPSIBLINGS) & ~WS_POPUP & ~WS_CAPTION & ~WS_THICKFRAME
    set_long(hwnd, GWL_STYLE, style)
    exstyle = get_long(hwnd, GWL_EXSTYLE)
    exstyle = (exstyle | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) & ~WS_EX_APPWINDOW
    set_long(hwnd, GWL_EXSTYLE, exstyle)

from __future__ import annotations

"""Silent helper that starts the visible lyrics app with official Cloud Music.

This process has no window, tray, or lyric chip. It must not inject into
``cloudmusic.exe``. After login it just waits, launches the real app when
the official client appears, and keeps waiting after that app quits.
"""

import logging
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from .netease_detect import official_netease_running
from .store import load_settings
from .win_shell import launch_command_parts

log = logging.getLogger(__name__)

HELPER_MUTEX_NAME = "Local\\NeteaseTaskbarLyricsWatcher"
HELPER_PID_NAME = "watcher.pid"
STARTING_PID_NAME = "starting.pid"
POLL_SEC = 0.4
LAUNCH_GRACE_SEC = 8.0
ERROR_ALREADY_EXISTS = 183


def helper_should_keep_running(launch_on_startup: bool, launch_with_netease: bool) -> bool:
    """The helper is only needed when lyrics should follow Cloud Music's lifetime."""

    return bool(launch_with_netease) and not bool(launch_on_startup)


def helper_should_launch(netease_running: bool, main_app_running: bool) -> bool:
    return bool(netease_running) and not bool(main_app_running)


def watch_step(
    *,
    netease_running: bool,
    main_app_running: bool,
    keep_running: bool,
    launch: Callable[[], object] | None = None,
) -> str:
    """Run one helper tick. Returns ``launch``, ``wait``, or ``stop``."""

    if not keep_running:
        return "stop"
    if helper_should_launch(netease_running, main_app_running):
        if launch is not None:
            launch()
        return "launch"
    return "wait"


def startup_in_progress(
    launched_at: float | None,
    now: float,
    *,
    grace_sec: float = LAUNCH_GRACE_SEC,
) -> bool:
    """True for a short window after the helper itself spawned the visible app."""

    if launched_at is None:
        return False
    return (now - launched_at) < grace_sec


def mark_visible_app_starting(
    pid: int | None = None,
    path: Path | None = None,
    process_exists: Callable[[int], bool] | None = None,
) -> None:
    """Record that a visible app process has been spawned or has begun starting."""

    dest = path or _default_starting_pid_path()
    if dest is None:
        return
    if _pid_file_alive(dest, process_exists):
        return
    try:
        dest.write_text(str(int(os.getpid() if pid is None else pid)), encoding="utf-8")
    except OSError:
        pass


def clear_visible_app_starting(path: Path | None = None, *, only_pid: int | None = None) -> None:
    dest = path or _default_starting_pid_path()
    if dest is None:
        return
    if only_pid is not None and dest.is_file():
        try:
            if int(dest.read_text(encoding="utf-8").strip()) != int(only_pid):
                return
        except (OSError, ValueError):
            pass
    try:
        dest.unlink(missing_ok=True)
    except OSError:
        pass


def main_app_seems_running(
    *,
    pid_path: Path | None = None,
    process_exists: Callable[[int], bool] | None = None,
    beacon_present: Callable[[], bool] | None = None,
    starting_pid_path: Path | None = None,
) -> bool:
    """Best-effort check that the visible lyrics app is already up or starting."""

    if beacon_present is not None:
        try:
            if beacon_present():
                return True
        except Exception:
            pass
    explicit = pid_path is not None or starting_pid_path is not None
    path = pid_path
    if path is None and not explicit:
        try:
            from .store import config_dir

            path = config_dir() / "instance.pid"
        except Exception:
            path = None
    if path is not None and _pid_file_alive(path, process_exists):
        return True
    starting = starting_pid_path
    if starting is None and not explicit:
        starting = _default_starting_pid_path()
    return bool(starting is not None and _pid_file_alive(starting, process_exists))


def start_helper_process() -> bool:
    """Start the silent helper if it is not already running. Returns True if spawned."""

    if helper_is_running():
        return False
    target, arguments, workdir, _icon = launch_command_parts(mode="watch")
    return bool(spawn_detached(target, arguments, workdir))


def helper_is_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        k32 = _kernel32()
        k32.SetLastError(0)
        handle = k32.OpenMutexW(0x00100000, False, HELPER_MUTEX_NAME)  # SYNCHRONIZE
        if handle:
            k32.CloseHandle(handle)
            return True
    except Exception:
        return False
    return False


def spawn_detached(target: str, arguments: str, workdir: str) -> subprocess.Popen | None:
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "windows"
    argv = [target, *([part for part in arguments.split(" ") if part])]
    kwargs: dict = {
        "args": argv,
        "cwd": workdir,
        "env": env,
        "close_fds": True,
    }
    if sys.platform == "win32":
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        kwargs["creationflags"] = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        kwargs["stdout"] = subprocess.DEVNULL
        kwargs["stderr"] = subprocess.DEVNULL
        kwargs["stdin"] = subprocess.DEVNULL
    try:
        return subprocess.Popen(**kwargs)
    except OSError as exc:
        log.warning("无法启动进程 %s: %s", argv, exc)
        return None


def launch_visible_app() -> subprocess.Popen | None:
    target, arguments, workdir, _icon = launch_command_parts(mode="app")
    proc = spawn_detached(target, arguments, workdir)
    if proc is not None and int(getattr(proc, "pid", 0) or 0) > 0:
        mark_visible_app_starting(int(proc.pid))
        log.info("正在启动歌词程序")
    return proc


def main() -> None:
    _configure_helper_logging()
    mutex = _claim_helper_mutex()
    if mutex is None:
        log.info("歌词助手已在运行")
        return
    try:
        _write_helper_pid()
        log.info("歌词助手已在后台等待网易云音乐")
        launched_at: float | None = None
        while True:
            settings = load_settings()
            keep = helper_should_keep_running(settings.launch_on_startup, settings.launch_with_netease)
            running = main_app_seems_running(beacon_present=_beacon_present)
            if running:
                launched_at = None
            now = time.monotonic()
            action = watch_step(
                netease_running=official_netease_running(force=True),
                main_app_running=running or startup_in_progress(launched_at, now),
                keep_running=keep,
                launch=launch_visible_app,
            )
            if action == "launch":
                launched_at = now
            if action == "stop":
                log.info("启动选项已关闭，歌词助手退出")
                break
            time.sleep(POLL_SEC)
    finally:
        _release_helper_mutex(mutex)
        _clear_helper_pid()


def _configure_helper_logging() -> None:
    try:
        from .store import config_dir

        path = config_dir() / "lyrics.log"
        logging.basicConfig(
            filename=str(path),
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(message)s",
            encoding="utf-8",
        )
    except Exception:
        logging.basicConfig(level=logging.INFO)


def _default_starting_pid_path() -> Path | None:
    try:
        from .store import config_dir

        return config_dir() / STARTING_PID_NAME
    except Exception:
        return None


def _pid_file_alive(path: Path | None, process_exists: Callable[[int], bool] | None = None) -> bool:
    if path is None or not path.is_file():
        return False
    try:
        pid = int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return False
    if pid <= 0:
        return False
    exists = process_exists or _pid_exists
    try:
        return bool(exists(pid))
    except Exception:
        return False


def _write_helper_pid() -> None:
    try:
        from .store import config_dir

        (config_dir() / HELPER_PID_NAME).write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass


def _clear_helper_pid() -> None:
    try:
        from .store import config_dir

        path = config_dir() / HELPER_PID_NAME
        if path.is_file():
            path.unlink()
    except OSError:
        pass


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
    k32 = _kernel32()
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return False
    k32.CloseHandle(handle)
    return True


def _beacon_present() -> bool:
    if sys.platform != "win32":
        return False
    # Keep this title in sync with app.BEACON_TITLE, but do not import app
    # (that would pull in Qt for a process that must stay silent).
    BEACON_TITLE = "NeteaseTaskbarLyricsInstance"
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = ctypes.c_void_p
        hwnd = int(user32.FindWindowW(BEACON_TITLE, None) or 0)
        if not hwnd:
            hwnd = int(user32.FindWindowW(None, BEACON_TITLE) or 0)
        return bool(hwnd)
    except Exception:
        return False


def _kernel32():
    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenMutexW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
    k32.OpenMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.SetLastError.argtypes = [ctypes.c_uint32]
    return k32


def _claim_helper_mutex():
    if sys.platform != "win32":
        return 1
    k32 = _kernel32()
    k32.SetLastError(0)
    handle = k32.CreateMutexW(None, True, HELPER_MUTEX_NAME)
    if not handle:
        return None
    import ctypes

    if int(ctypes.get_last_error()) == ERROR_ALREADY_EXISTS:
        k32.CloseHandle(handle)
        return None
    return handle


def _release_helper_mutex(handle) -> None:
    if sys.platform != "win32" or not handle:
        return
    try:
        _kernel32().CloseHandle(handle)
    except Exception:
        pass

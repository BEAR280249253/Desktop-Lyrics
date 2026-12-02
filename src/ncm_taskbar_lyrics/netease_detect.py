from __future__ import annotations

"""Detect the official NetEase Cloud Music desktop client.

The watcher cannot inject into ``cloudmusic.exe``, so it looks for that
process and/or the official ``OrpheusBrowserHost`` window already used
elsewhere in this app.
"""

import sys
import time
from collections.abc import Callable, Sequence

ORPHEUS_CLASS = "OrpheusBrowserHost"
PROCESS_NAME = "cloudmusic.exe"
_CACHE_SEC = 0.4
_cache: tuple[float, bool] | None = None


def official_netease_present(
    *,
    orpheus_hwnd: int = 0,
    process_ids: Sequence[int] = (),
) -> bool:
    """Return True when the official client window or process is present."""

    if int(orpheus_hwnd or 0) != 0:
        return True
    return any(int(pid) > 0 for pid in process_ids)


def probe_official_netease(
    *,
    find_orpheus_hwnd: Callable[[], int],
    list_process_ids: Callable[[], Sequence[int]],
) -> bool:
    """Run one detection pass with injectable window and process lookups."""

    try:
        hwnd = int(find_orpheus_hwnd() or 0)
    except Exception:
        hwnd = 0
    try:
        pids = tuple(list_process_ids() or ())
    except Exception:
        pids = ()
    return official_netease_present(orpheus_hwnd=hwnd, process_ids=pids)


def official_netease_running(*, now: float | None = None, force: bool = False) -> bool:
    """Whether the official Windows client appears to be running.

    Results are cached briefly so the UI tick can call this often.
    """

    global _cache
    moment = time.monotonic() if now is None else now
    if not force and _cache is not None and moment - _cache[0] < _CACHE_SEC:
        return _cache[1]
    present = _probe_windows() if sys.platform == "win32" else False
    _cache = (moment, present)
    return present


def reset_detect_cache() -> None:
    global _cache
    _cache = None


def _probe_windows() -> bool:
    try:
        from .controls import _cloudmusic_pids

        return bool(_cloudmusic_pids())
    except Exception:
        return False

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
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


@dataclass(frozen=True)
class Taskbar:
    edge: str
    screen: Rect
    thickness: int
    auto_hide: bool


def taskbar_from_geometries(screen: Rect, work: Rect, edge_hint: str | None = None) -> Taskbar:
    """Infer the taskbar from the screen rectangle and the work area.

    Both rectangles are in the same coordinate space (Qt logical pixels).
    A work area that fills the screen means the taskbar is hidden or
    auto-hidden; ``edge_hint`` can still name the edge.
    """

    left = max(0, work.x - screen.x)
    top = max(0, work.y - screen.y)
    right = max(0, screen.right - work.right)
    bottom = max(0, screen.bottom - work.bottom)
    insets = {"left": left, "top": top, "right": right, "bottom": bottom}
    edge, thickness = max(insets.items(), key=lambda item: item[1])
    if thickness <= 1:
        return Taskbar(
            edge=edge_hint or "bottom",
            screen=screen,
            thickness=0,
            auto_hide=True,
        )
    return Taskbar(edge=edge, screen=screen, thickness=thickness, auto_hide=False)


def place_window(
    taskbar: Taskbar,
    window_w: int,
    window_h: int,
    *,
    dock: str,
    align: str,
    margin: int,
    offset_x: int,
    offset_y: int,
    inset: int = 0,
) -> tuple[int, int]:
    """Return the top-left of the window so the visible card docks to the taskbar.

    ``inset`` is the transparent shadow around the card inside the window.
    ``align`` follows the long axis of the taskbar: left/center/right on a
    horizontal taskbar, and top/center/bottom on a vertical one. The values
    ``left`` and ``top`` both mean the start of that axis; ``right`` and
    ``bottom`` both mean the end. ``center`` is the middle.
    """

    card_w = max(1, window_w - inset * 2)
    card_h = max(1, window_h - inset * 2)
    screen = taskbar.screen
    thickness = taskbar.thickness
    edge = taskbar.edge
    along = _along(align)

    if edge == "bottom":
        taskbar_top = screen.bottom - thickness
        if dock == "overlay" and thickness > 0:
            y = int(taskbar_top + thickness / 2 - card_h / 2)
        else:
            y = taskbar_top - margin - card_h
        y = _clamp(y, screen.y, screen.bottom - card_h)
        x = _place_along(screen.x, screen.w, card_w, along, margin)
    elif edge == "top":
        if dock == "overlay" and thickness > 0:
            y = int(screen.y + thickness / 2 - card_h / 2)
        else:
            y = screen.y + thickness + margin
        y = _clamp(y, screen.y, screen.bottom - card_h)
        x = _place_along(screen.x, screen.w, card_w, along, margin)
    elif edge == "left":
        if dock == "overlay" and thickness > 0:
            x = int(screen.x + thickness / 2 - card_w / 2)
        else:
            x = screen.x + thickness + margin
        x = _clamp(x, screen.x, screen.right - card_w)
        y = _place_along(screen.y, screen.h, card_h, along, margin)
    else:
        taskbar_left = screen.right - thickness
        if dock == "overlay" and thickness > 0:
            x = int(taskbar_left + thickness / 2 - card_w / 2)
        else:
            x = taskbar_left - margin - card_w
        x = _clamp(x, screen.x, screen.right - card_w)
        y = _place_along(screen.y, screen.h, card_h, along, margin)

    return x - inset + offset_x, y - inset + offset_y


def _along(align: str) -> str:
    if align in {"left", "top", "start"}:
        return "start"
    if align in {"right", "bottom", "end"}:
        return "end"
    return "center"


def _place_along(origin: int, span: int, size: int, along: str, margin: int) -> int:
    if along == "start":
        value = origin + margin
    elif along == "end":
        value = origin + span - margin - size
    else:
        value = origin + (span - size) // 2
    return _clamp(value, origin, origin + span - size)


def _clamp(value: int, low: int, high: int) -> int:
    if high < low:
        return low
    return max(low, min(value, high))


def largest_horizontal_gap(band: Rect, blocked: list[Rect], margin: int = 0) -> Rect:
    """Return the widest free stretch along a horizontal taskbar band."""

    cuts = [band.x]
    for item in blocked:
        if item.w <= 0 or item.h <= 0:
            continue
        if item.bottom <= band.y or item.y >= band.bottom:
            continue
        cuts.append(max(band.x, min(band.right, item.x)))
        cuts.append(max(band.x, min(band.right, item.right)))
    cuts.append(band.right)
    cuts = sorted(cuts)
    best = Rect(band.x, band.y, 0, band.h)
    for start, end in zip(cuts, cuts[1:]):
        width = end - start
        if width > best.w:
            best = Rect(start, band.y, width, band.h)
    if margin and best.w > margin * 2:
        return Rect(best.x + margin, best.y, best.w - margin * 2, best.h)
    return best


def place_in_taskbar_gap(
    gap: Rect,
    window_w: int,
    window_h: int,
    *,
    align: str = "start",
    offset_x: int = 0,
) -> tuple[int, int]:
    """Place a child window inside a free taskbar gap.

    Coordinates stay in whatever space the gap uses. ``align`` of ``end``
    puts the window next to the clock/tray side of a bottom taskbar.
    Height is expected to already match the taskbar; the y origin is the
    gap's top.
    """

    width = min(max(1, window_w), max(1, gap.w))
    height = min(max(1, window_h), max(1, gap.h))
    along = _along(align)
    if along == "start":
        x = gap.x
    elif along == "end":
        x = gap.right - width
    else:
        x = gap.x + (gap.w - width) // 2
    x = _clamp(x + offset_x, gap.x, gap.right - width)
    y = gap.y + (gap.h - height) // 2
    return x, y


def gap_beside_tray(band: Rect, occupied: list[Rect], margin: int = 0) -> Rect:
    """Return the free stretch immediately left of the rightmost occupied block.

    On a bottom Windows taskbar that block is the clock and notification area,
    so the lyrics sit in the same row, just to the left of the time.
    """

    items: list[Rect] = []
    for item in occupied:
        if item.w <= 0 or item.h <= 0:
            continue
        if item.bottom <= band.y or item.y >= band.bottom:
            continue
        left = max(band.x, item.x)
        right = min(band.right, item.right)
        if right > left:
            items.append(Rect(left, band.y, right - left, band.h))
    if not items:
        gap = band
    else:
        tray = max(items, key=lambda item: item.right)
        left_edge = band.x
        for item in items:
            if item is not tray and item.right <= tray.x + 1:
                left_edge = max(left_edge, item.right)
        gap = Rect(left_edge, band.y, max(0, tray.x - left_edge), band.h)
        if gap.w < 80:
            gap = largest_horizontal_gap(band, occupied, margin=0)
    if margin and gap.w > margin * 2:
        return Rect(gap.x + margin, gap.y, gap.w - margin * 2, gap.h)
    return gap


def gap_on_left_side(band: Rect, occupied: list[Rect], margin: int = 0, min_width: int = 80) -> Rect:
    """Return the first wide free stretch from the left of the taskbar.

    On a centered Windows 11 taskbar this is the empty area after the
    widgets/Start cluster and before the app icons, not the gap by the clock.
    """

    cuts = [band.x]
    for item in occupied:
        if item.w <= 0 or item.h <= 0:
            continue
        if item.bottom <= band.y or item.y >= band.bottom:
            continue
        cuts.append(max(band.x, min(band.right, item.x)))
        cuts.append(max(band.x, min(band.right, item.right)))
    cuts.append(band.right)
    cuts = sorted(cuts)
    chosen = None
    for start, end in zip(cuts, cuts[1:]):
        width = end - start
        if width >= min_width:
            chosen = Rect(start, band.y, width, band.h)
            break
    if chosen is None:
        chosen = largest_horizontal_gap(band, occupied, margin=0)
    if margin and chosen.w > margin * 2:
        return Rect(chosen.x + margin, chosen.y, chosen.w - margin * 2, chosen.h)
    return chosen

"""Pure layout helpers for the embedded taskbar lyric chip.

The flyout song title (歌名) uses 14px DemiBold of the user's UI family.
The chip matches that face and weight, shrinking only the pixel size when
two lines cannot fit inside the taskbar height.
"""

from __future__ import annotations

# Same as Lens FONT_CONTROL used for the hover-flyout title.
TITLE_SIZE = 14
MIN_SIZE = 10
LINE_GAP = 2
PAD_Y = 4
PAD_X = 14


def choose_chip_font_size(
    available_height: int,
    two_lines: bool,
    line_height_for_size,
) -> int:
    """Largest size in [MIN_SIZE, TITLE_SIZE] whose lines fit in available_height."""
    count = 2 if two_lines else 1
    gap = LINE_GAP if two_lines else 0
    for size in range(TITLE_SIZE, MIN_SIZE - 1, -1):
        needed = int(line_height_for_size(size)) * count + gap + PAD_Y
        if needed <= available_height:
            return size
    return MIN_SIZE


def chip_line_rects(
    width: int,
    height: int,
    line_h: int,
    two_lines: bool,
    pad_x: int = PAD_X,
    gap: int = LINE_GAP,
) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float] | None]:
    """Vertically centered, left-aligned boxes as (x, y, w, h).

    A single line is centered with no reserved gap for a missing second line.
    """
    content_h = line_h * (2 if two_lines else 1) + (gap if two_lines else 0)
    top = max(0.0, (float(height) - float(content_h)) / 2.0)
    text_w = max(20.0, float(width) - pad_x * 2)
    lyric = (float(pad_x), top, text_w, float(line_h))
    if not two_lines:
        return lyric, None
    nxt = (float(pad_x), top + line_h + gap, text_w, float(line_h))
    return lyric, nxt


def should_show_next(primary: str, next_line: str) -> bool:
    current = (primary or "").strip()
    upcoming = (next_line or "").strip()
    return bool(upcoming) and upcoming != current

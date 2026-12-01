"""Pure layout helpers for the embedded taskbar lyric chip.

The chip uses the user's font family and a DemiBold weight, with a
preferred pixel size from settings. The size shrinks only when the
chosen lines would overflow the taskbar height.
"""

from __future__ import annotations

# Same as Lens FONT_CONTROL used for the hover-flyout title.
TITLE_SIZE = 14
MIN_SIZE = 10
LINE_GAP = 2
MIN_GAP = 0
MAX_GAP = 20
PAD_Y = 4
PAD_X = 14
NEXT_LINE_ALPHA = 0.62
AUTO_INK_ALPHA = 235
AUTO_LIGHT_INK = (22, 22, 22)
AUTO_DARK_INK = (255, 255, 255)


def clamp_line_spacing(value: int) -> int:
    try:
        return max(MIN_GAP, min(MAX_GAP, int(value)))
    except (TypeError, ValueError):
        return LINE_GAP


def choose_chip_font_size(
    available_height: int,
    two_lines: bool,
    line_height_for_size,
    preferred: int | None = None,
    gap: int | None = None,
) -> int:
    """Largest size in [MIN_SIZE, preferred] whose lines fit in available_height.

    ``preferred`` is the user's chosen size. It may be smaller or larger
    than the old 14px title size; it is never allowed to overflow the bar.
    ``gap`` is the space between the two chip lines; one-line mode uses 0.
    """
    preferred = TITLE_SIZE if preferred is None else int(preferred)
    preferred = max(MIN_SIZE, preferred)
    count = 2 if two_lines else 1
    gap = 0 if not two_lines else (LINE_GAP if gap is None else clamp_line_spacing(gap))
    for size in range(preferred, MIN_SIZE - 1, -1):
        needed = int(line_height_for_size(size)) * count + gap + PAD_Y
        if needed <= available_height:
            return size
    return MIN_SIZE


def choose_chip_line_spacing(
    available_height: int,
    line_h: int,
    preferred_gap: int,
    two_lines: bool,
) -> int:
    """Largest gap in [MIN_GAP, preferred] that keeps two lines inside the bar."""
    if not two_lines:
        return 0
    preferred = clamp_line_spacing(preferred_gap)
    max_fit = int(available_height) - 2 * int(line_h) - PAD_Y
    return max(MIN_GAP, min(preferred, max_fit))


def fit_chip_layout(
    available_height: int,
    two_lines: bool,
    line_height_for_size,
    preferred_size: int | None = None,
    preferred_gap: int = LINE_GAP,
) -> tuple[int, int]:
    """Return (font_size, gap) that fits in available_height.

    The preferred gap is kept when possible, shrinking the font the same
    way 字号 is capped. If even the minimum font cannot make room, the
    gap itself is capped so two lines plus padding stay inside the chip.
    One-line mode returns a gap of 0 and ignores preferred_gap.
    """
    gap = clamp_line_spacing(preferred_gap) if two_lines else 0
    size = choose_chip_font_size(
        available_height,
        two_lines,
        line_height_for_size,
        preferred=preferred_size,
        gap=gap,
    )
    if two_lines:
        line_h = int(line_height_for_size(size))
        gap = choose_chip_line_spacing(available_height, line_h, gap, True)
    return size, gap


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


def parse_hex_rgba(value: str, fallback: tuple[int, int, int, int] = (42, 49, 56, 255)) -> tuple[int, int, int, int]:
    text = (value or "").strip()
    if text.startswith("#"):
        text = text[1:]
    if len(text) == 6:
        try:
            red = int(text[0:2], 16)
            green = int(text[2:4], 16)
            blue = int(text[4:6], 16)
            return red, green, blue, 255
        except ValueError:
            return fallback
    if len(text) == 8:
        try:
            red = int(text[0:2], 16)
            green = int(text[2:4], 16)
            blue = int(text[4:6], 16)
            alpha = int(text[6:8], 16)
            return red, green, blue, alpha
        except ValueError:
            return fallback
    return fallback


def chip_ink_rgba(
    text_color_auto: bool,
    text_color: str,
    light_theme: bool,
) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
    """Return (current-line, next-line) RGBA tuples for the embedded chip.

    Auto mode follows the system taskbar: dark ink on a light bar, light
    ink on a dark bar. A custom color is used as-is, with the next line at
    the same hue and about 62% of that alpha.
    """
    if text_color_auto:
        base = AUTO_LIGHT_INK if light_theme else AUTO_DARK_INK
        primary = (base[0], base[1], base[2], AUTO_INK_ALPHA)
    else:
        primary = parse_hex_rgba(text_color)
    next_line = (primary[0], primary[1], primary[2], int(primary[3] * NEXT_LINE_ALPHA))
    return primary, next_line

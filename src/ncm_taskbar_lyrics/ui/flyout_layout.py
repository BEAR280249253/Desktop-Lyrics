from __future__ import annotations

"""Qt-free layout math for the hover flyout.

The card is a wide landscape panel: a square cover column on the left,
text to the right, then a transport row and a full-width progress bar.
The cover column is reserved whenever covers are enabled, even if the
artwork has not loaded, so the card does not collapse into a square.
"""

from ..controls import CONTROL_SIZE

PAD = 16
GAP = 16
COVER_SIDE = 72
PROGRESS_H = 7
PROGRESS_GAP = 16
CONTROL_TOP_GAP = 8


def cover_column_width(hover_cover: bool) -> int:
    return COVER_SIDE if hover_cover else 0


def flyout_content_size(
    *,
    hover_cover: bool,
    text_w: int,
    text_h: int,
    show_progress: bool,
    max_width: int,
    min_width: int = 240,
) -> tuple[int, int]:
    """Return the inner (no shadow) width and height of the flyout card."""

    cover_side = cover_column_width(hover_cover)
    cover_gap = GAP if cover_side else 0
    progress_space = (PROGRESS_GAP + PROGRESS_H) if show_progress else 0
    controls_space = CONTROL_TOP_GAP + CONTROL_SIZE
    inner_w = PAD * 2 + cover_side + cover_gap + text_w
    inner_h = PAD * 2 + max(cover_side, text_h) + controls_space + progress_space
    inner_w = max(min_width, min(max_width, inner_w))
    inner_h = max(72 + controls_space, inner_h)
    return inner_w, inner_h

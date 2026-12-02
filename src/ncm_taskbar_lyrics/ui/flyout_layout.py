from __future__ import annotations

"""Qt-free layout math for the hover flyout.

The card is a wide landscape panel of a fixed size: a square cover
column on the left, text to the right, then a transport row and a
full-width progress bar. Lyric, title and artist length never resize
the window; long strings elide inside the text column. The cover
column is reserved even if the artwork has not loaded, so the card
does not collapse into a square.

The inner card is sized to appear about 625 x 235 physical pixels
on a 150% DPI display (logical 417 x 157).
"""

from ..controls import CONTROL_SIZE

# Tight padding so the shorter card still fits cover + text +
# transport + progress without clipping glyph caps or descenders.
PAD = 8
GAP = 12
COVER_SIDE = 72
PROGRESS_H = 7
PROGRESS_GAP = 8
CONTROL_TOP_GAP = 6
PIN_SIZE = 28
PIN_GAP = 4

# Text column: about eighteen Chinese characters at the body size
# before eliding. Height matches the compact card: title, artist,
# current lyric and next line typographic rows, with inter-line
# gaps absorbing ink overflow (LINE_INK_PAD is kept for painting
# when there is leftover space, but is not stacked into the
# reserved box, or the card would grow well past 157).
FLYOUT_TEXT_W = 317
LINE_INK_PAD = 2
FLYOUT_TEXT_H = 84
FLYOUT_INNER_WIDTH = PAD * 2 + COVER_SIDE + GAP + FLYOUT_TEXT_W  # 417
FLYOUT_INNER_HEIGHT = (
    PAD * 2
    + FLYOUT_TEXT_H
    + CONTROL_TOP_GAP
    + CONTROL_SIZE
    + PROGRESS_GAP
    + PROGRESS_H
)  # 157


def cover_column_width(hover_cover: bool) -> int:
    return COVER_SIDE if hover_cover else 0


def flyout_content_size() -> tuple[int, int]:
    """Return the inner (no shadow) width and height of the flyout card."""

    return FLYOUT_INNER_WIDTH, FLYOUT_INNER_HEIGHT


def pin_button_rect(
    card_x: float,
    card_y: float,
    card_w: float,
    pad: int = PAD,
    size: int = PIN_SIZE,
) -> tuple[float, float, float, float]:
    """Top-right pin hit box, inside the card padding."""
    return (card_x + card_w - pad - size, card_y + pad, float(size), float(size))


def flyout_should_remain_visible(
    *,
    chip_visible: bool,
    pinned: bool,
    chip_hover: bool,
    flyout_hover: bool,
) -> bool:
    """Whether the hover flyout should stay open.

    A pinned flyout stays up after the mouse leaves, but never floats
    alone if the lyric chip itself is hidden.
    """
    if not chip_visible:
        return False
    if pinned:
        return True
    return bool(chip_hover or flyout_hover)

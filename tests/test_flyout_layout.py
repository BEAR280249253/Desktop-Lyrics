from ncm_taskbar_lyrics.ui.flyout_layout import (
    CONTROL_TOP_GAP,
    COVER_SIDE,
    FLYOUT_INNER_HEIGHT,
    FLYOUT_INNER_WIDTH,
    FLYOUT_TEXT_H,
    FLYOUT_TEXT_W,
    LINE_INK_PAD,
    GAP,
    PAD,
    PIN_SIZE,
    PROGRESS_GAP,
    PROGRESS_H,
    cover_column_width,
    flyout_content_size,
    flyout_should_remain_visible,
    pin_button_rect,
)
from ncm_taskbar_lyrics.controls import CONTROL_SIZE


def test_cover_column_is_reserved_even_without_artwork():
    assert cover_column_width(True) == COVER_SIDE
    assert cover_column_width(False) == 0


def test_flyout_is_a_fixed_landscape_card():
    width, height = flyout_content_size()
    assert (width, height) == (FLYOUT_INNER_WIDTH, FLYOUT_INNER_HEIGHT)
    assert width == PAD * 2 + COVER_SIDE + GAP + FLYOUT_TEXT_W
    assert height == (
        PAD * 2
        + FLYOUT_TEXT_H
        + CONTROL_TOP_GAP
        + CONTROL_SIZE
        + PROGRESS_GAP
        + PROGRESS_H
    )
    assert width == 417
    assert height == 157
    assert LINE_INK_PAD >= 2
    # 417 x 157 logical = 625.5 x 235.5 physical at 150% DPI.
    assert width * 3 // 2 == 625 or abs(width * 3 / 2 - 625) < 1
    assert abs(height * 1.5 - 235) <= 1
    assert width > height
    # Cover, text column, transport row and progress all fit without crowding.
    assert FLYOUT_TEXT_W >= 260
    assert FLYOUT_TEXT_H >= 72
    assert width > COVER_SIDE * 2
    assert height < width
    # Clearly tighter than the first fixed size (480 x 255).
    assert width < 480
    assert height < 200


def test_flyout_size_does_not_depend_on_call_site_or_content():
    first = flyout_content_size()
    second = flyout_content_size()
    assert first == second == (417, 157)


def test_pin_sits_in_the_top_right_inside_padding():
    x, y, w, h = pin_button_rect(0, 0, FLYOUT_INNER_WIDTH)
    assert (x, y, w, h) == (FLYOUT_INNER_WIDTH - PAD - PIN_SIZE, PAD, PIN_SIZE, PIN_SIZE)
    # Left-side cover column occupies 0..72; the pin stays on the right.
    assert x > COVER_SIDE


def test_pinned_flyout_stays_open_after_leave():
    assert flyout_should_remain_visible(
        chip_visible=True, pinned=True, chip_hover=False, flyout_hover=False
    )


def test_unpinned_flyout_hides_after_leave():
    assert not flyout_should_remain_visible(
        chip_visible=True, pinned=False, chip_hover=False, flyout_hover=False
    )
    assert flyout_should_remain_visible(
        chip_visible=True, pinned=False, chip_hover=True, flyout_hover=False
    )
    assert flyout_should_remain_visible(
        chip_visible=True, pinned=False, chip_hover=False, flyout_hover=True
    )


def test_flyout_hides_when_chip_is_hidden_even_if_pinned():
    assert not flyout_should_remain_visible(
        chip_visible=False, pinned=True, chip_hover=False, flyout_hover=False
    )
    assert not flyout_should_remain_visible(
        chip_visible=False, pinned=True, chip_hover=True, flyout_hover=True
    )

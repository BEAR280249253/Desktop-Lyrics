from ncm_taskbar_lyrics.ui.flyout_layout import (
    CONTROL_TOP_GAP,
    COVER_SIDE,
    GAP,
    PAD,
    PIN_SIZE,
    cover_column_width,
    flyout_content_size,
    flyout_should_remain_visible,
    pin_button_rect,
)


def test_cover_column_is_reserved_even_without_artwork():
    assert cover_column_width(True) == COVER_SIDE
    assert cover_column_width(False) == 0


def test_cover_keeps_the_card_landscape():
    text_w, text_h = 220, 120
    wide, tall = flyout_content_size(
        hover_cover=True,
        text_w=text_w,
        text_h=text_h,
        show_progress=True,
        max_width=420,
    )
    narrow, also_tall = flyout_content_size(
        hover_cover=False,
        text_w=text_w,
        text_h=text_h,
        show_progress=True,
        max_width=420,
    )
    assert wide - narrow == COVER_SIDE + GAP
    assert tall == also_tall
    assert wide > tall
    # Controls sit under the cover/text row and must not dominate the height.
    assert CONTROL_TOP_GAP < 16 or CONTROL_TOP_GAP == 8
    assert tall < wide



def test_pin_sits_in_the_top_right_inside_padding():
    x, y, w, h = pin_button_rect(0, 0, 320)
    assert (x, y, w, h) == (320 - PAD - PIN_SIZE, PAD, PIN_SIZE, PIN_SIZE)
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

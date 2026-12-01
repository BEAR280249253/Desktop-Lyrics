from ncm_taskbar_lyrics.ui.flyout_layout import (
    CONTROL_TOP_GAP,
    COVER_SIDE,
    GAP,
    flyout_content_size,
    cover_column_width,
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

from ncm_taskbar_lyrics.chip_layout import (
    AUTO_DARK_INK,
    AUTO_INK_ALPHA,
    AUTO_LIGHT_INK,
    LINE_GAP,
    MIN_SIZE,
    NEXT_LINE_ALPHA,
    PAD_Y,
    TITLE_SIZE,
    chip_ink_rgba,
    choose_chip_font_size,
    choose_chip_line_spacing,
    chip_line_rects,
    fit_chip_layout,
    should_show_next,
)


def _height(size: int) -> int:
    # Typical YaHei UI metrics: a bit taller than the pixel size.
    return size + 6


def test_prefers_title_size_when_two_lines_fit() -> None:
    # 20*2 + 2 gap + 4 pad = 46, fits in a 48px taskbar.
    assert choose_chip_font_size(48, True, lambda size: 20 if size == 14 else size + 6) == TITLE_SIZE


def test_shrinks_when_title_size_is_too_tall() -> None:
    def heights(size: int) -> int:
        return 24 if size >= 14 else size + 6

    chosen = choose_chip_font_size(48, True, heights)
    assert chosen < TITLE_SIZE
    assert chosen >= MIN_SIZE
    # 13+6=19, 19*2+2+4=44 <= 48
    assert chosen == 13


def test_single_line_can_keep_title_size() -> None:
    assert choose_chip_font_size(48, False, lambda size: 22) == TITLE_SIZE


def test_two_line_block_is_centered_and_inside_bar() -> None:
    lyric, nxt = chip_line_rects(200, 48, 20, True)
    assert nxt is not None
    assert lyric[1] >= 0
    assert nxt[1] + nxt[3] <= 48
    assert lyric[0] == nxt[0] == 14
    # 20+2+20 = 42, top = 3
    assert lyric[1] == 3
    assert nxt[1] == 25


def test_single_line_has_no_reserved_gap() -> None:
    lyric, nxt = chip_line_rects(200, 48, 20, False)
    assert nxt is None
    # centered: (48-20)/2 = 14
    assert lyric[1] == 14


def test_should_show_next() -> None:
    assert should_show_next("当前句", "下一句")
    assert not should_show_next("当前句", "")
    assert not should_show_next("同一句", "同一句")
    assert not should_show_next("", "下一句") is False or should_show_next("", "下一句")
    # An upcoming line with an empty primary can still show if we have text;
    # the helper only hides blanks and duplicates. Empty primary + next is true.
    assert should_show_next("", "下一句")
    assert should_show_next("  当前  ", "下一句")


def test_uses_preferred_size_when_it_fits() -> None:
    assert choose_chip_font_size(48, False, lambda size: size + 6, preferred=18) == 18


def test_caps_preferred_size_to_taskbar_height() -> None:
    # Two lines: needed = 2*(size+6) + 2 gap + 4 pad = 2*size + 18.
    # For 48px, size 15 fits exactly (48) and 16 does not (50).
    chosen = choose_chip_font_size(48, True, lambda size: size + 6, preferred=32)
    assert chosen == 15
    assert chosen < 32


def test_allows_smaller_than_title_size() -> None:
    assert choose_chip_font_size(48, False, lambda size: size + 6, preferred=11) == 11


def test_auto_color_follows_system_and_ignores_stored_hex() -> None:
    primary, upcoming = chip_ink_rgba(True, "#2A3138", True)
    assert primary[:3] == AUTO_LIGHT_INK
    assert primary[3] == AUTO_INK_ALPHA
    assert upcoming[:3] == AUTO_LIGHT_INK
    assert upcoming[3] == int(AUTO_INK_ALPHA * NEXT_LINE_ALPHA)
    dark, _ = chip_ink_rgba(True, "#2A3138", False)
    assert dark[:3] == AUTO_DARK_INK
    assert primary[:3] != (0x2A, 0x31, 0x38)


def test_custom_color_uses_chosen_hex() -> None:
    primary, upcoming = chip_ink_rgba(False, "#FF8800", True)
    assert primary == (255, 136, 0, 255)
    assert upcoming[:3] == (255, 136, 0)
    assert upcoming[3] == int(255 * NEXT_LINE_ALPHA)
    # Auto would have been dark ink on a light taskbar; custom wins.
    auto, _ = chip_ink_rgba(True, "#FF8800", True)
    assert auto[:3] != primary[:3]


def test_default_spacing_matches_previous_layout() -> None:
    assert LINE_GAP == 2
    default = chip_line_rects(200, 48, 20, True)
    explicit = chip_line_rects(200, 48, 20, True, gap=LINE_GAP)
    assert default == explicit
    lyric, nxt = default
    assert nxt is not None
    # 20+2+20 = 42, top = 3 — same as the original two-line layout.
    assert lyric[1] == 3
    assert nxt[1] == 25
    assert nxt[1] == lyric[1] + 20 + LINE_GAP


def test_user_spacing_is_applied() -> None:
    lyric, nxt = chip_line_rects(200, 48, 18, True, gap=6)
    assert nxt is not None
    # 18+6+18 = 42, top = 3
    assert lyric[1] == 3
    assert nxt[1] == 27
    tight, tight_next = chip_line_rects(200, 48, 20, True, gap=0)
    assert tight_next is not None
    assert tight_next[1] == tight[1] + 20


def test_spacing_is_capped_so_two_lines_fit() -> None:
    # line_h=20, 2*20 + 4 pad = 44, so a 48px bar can take at most 4px of gap.
    gap = choose_chip_line_spacing(48, 20, preferred_gap=16, two_lines=True)
    assert gap == 4
    lyric, nxt = chip_line_rects(200, 48, 20, True, gap=gap)
    assert nxt is not None
    assert lyric[1] >= 0
    assert nxt[1] + nxt[3] <= 48
    size, fitted = fit_chip_layout(
        48, True, lambda value: value + 6, preferred_size=32, preferred_gap=20
    )
    assert size == MIN_SIZE
    assert fitted == 48 - 2 * (MIN_SIZE + 6) - PAD_Y
    assert 2 * (size + 6) + fitted + PAD_Y <= 48


def test_single_line_ignores_spacing() -> None:
    with_gap, missing = chip_line_rects(200, 48, 20, False, gap=16)
    without, also_missing = chip_line_rects(200, 48, 20, False, gap=0)
    assert missing is None and also_missing is None
    assert with_gap == without
    size, gap = fit_chip_layout(
        48, False, lambda value: value + 6, preferred_size=15, preferred_gap=16
    )
    assert gap == 0
    assert size == 15


def test_looser_gap_can_shrink_font_to_fit() -> None:
    # Default gap 2 lets size 15 fit exactly: 2*(15+6)+2+4=48.
    # Gap 8 needs 2*(s+6)+8+4=2s+24 <= 48, so s <= 12.
    size, gap = fit_chip_layout(
        48, True, lambda value: value + 6, preferred_size=15, preferred_gap=8
    )
    assert size == 12
    assert gap == 8


from ncm_taskbar_lyrics.chip_layout import (
    MIN_SIZE,
    TITLE_SIZE,
    choose_chip_font_size,
    chip_line_rects,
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

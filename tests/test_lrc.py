from ncm_taskbar_lyrics.lrc import apply_offset, merge_translation, parse_lrc


def test_parse_multiple_timestamps_and_word_times():
    lines, offset = parse_lrc(
        "[00:01.00][00:05.50]第一句<00:01.20>还在\n"
        "[00:09]第二句\n"
        "[offset:+500]\n"
    )
    assert offset == 500
    assert [(line.time_ms, line.text) for line in lines] == [
        (1000, "第一句还在"),
        (5500, "第一句还在"),
        (9000, "第二句"),
    ]


def test_positive_offset_shows_line_earlier():
    lines, _ = parse_lrc("[00:10.00]一句")
    shifted = apply_offset(lines, 500)
    assert shifted[0].time_ms == 9500


def test_merge_translation_by_nearest_timestamp():
    lines, _ = parse_lrc("[00:01.00]原文\n[00:05.00]下一句")
    merged = merge_translation(lines, "[00:01.20]翻译\n[00:08.00]太远了")
    assert merged[0].translation == "翻译"
    assert merged[1].translation == ""


def test_empty_document():
    lines, offset = parse_lrc("")
    assert lines == []
    assert offset == 0

from ncm_taskbar_lyrics.controls import (
    ACTION_LIKE,
    ACTION_NEXT,
    ACTION_PLAY_PAUSE,
    ACTION_PREV,
    CONTROL_ACTIONS,
    CONTROL_SIZE,
    LikeMemory,
    THBN_CLICKED,
    THUMB_BUTTON_IDS,
    action_button_id,
    control_row_rects,
    send_transport,
    thumb_command_wparam,
    uses_media_key_fallback,
)


def test_thumb_ids_match_official_3_1_44_order():
    assert THUMB_BUTTON_IDS[ACTION_PREV] == 0
    assert THUMB_BUTTON_IDS[ACTION_PLAY_PAUSE] == 1
    assert THUMB_BUTTON_IDS[ACTION_NEXT] == 2
    assert THUMB_BUTTON_IDS[ACTION_LIKE] == 3
    assert action_button_id("nope") is None


def test_thumb_command_packs_thbn_clicked_and_button_id():
    assert thumb_command_wparam(0) == (THBN_CLICKED << 16)
    assert thumb_command_wparam(1) == ((THBN_CLICKED << 16) | 1)
    assert thumb_command_wparam(3) == ((THBN_CLICKED << 16) | 3)
    hiword = thumb_command_wparam(2) >> 16
    loword = thumb_command_wparam(2) & 0xFFFF
    assert hiword == 0x1800
    assert loword == 2


def test_media_key_fallback_skips_like_and_unused_when_host_exists():
    assert uses_media_key_fallback(ACTION_PREV, host_found=False)
    assert uses_media_key_fallback(ACTION_PLAY_PAUSE, host_found=False)
    assert uses_media_key_fallback(ACTION_NEXT, host_found=False)
    assert not uses_media_key_fallback(ACTION_LIKE, host_found=False)
    assert not uses_media_key_fallback(ACTION_PREV, host_found=True)
    assert not uses_media_key_fallback(ACTION_LIKE, host_found=True)


def test_send_transport_posts_mapped_id_and_rejects_unknown():
    posted: list[tuple[str, int]] = []

    def post(action: str, button_id: int) -> bool:
        posted.append((action, button_id))
        return True

    assert send_transport(ACTION_NEXT, post=post) is True
    assert send_transport("nope", post=post) is False
    assert posted == [(ACTION_NEXT, 2)]


def test_like_memory_is_optimistic_and_per_song():
    memory = LikeMemory()
    assert memory.get(None) is None
    assert memory.get("100") is None
    assert memory.toggle("100") is True
    assert memory.get("100") is True
    assert memory.toggle("100") is False
    assert memory.get("100") is False
    memory.set("200", True)
    assert memory.get("200") is True
    assert memory.get("100") is False
    memory.clear()
    assert memory.get("200") is None


def test_control_row_is_centered_and_evenly_spaced():
    boxes = control_row_rects(0, 240, 10, size=36, gap=16)
    assert list(boxes) == list(CONTROL_ACTIONS)
    # 4 * 36 + 3 * 16 = 192, so left inset is (240 - 192) / 2 = 24
    xs = [box[0] for box in boxes.values()]
    assert xs == [24, 76, 128, 180]
    for _action, (_x, y, w, h) in boxes.items():
        assert y == 10
        assert (w, h) == (36, 36)
    # no overlap
    rights = [x + w for x, _y, w, _h in boxes.values()]
    for left, right in zip(xs[1:], rights[:-1]):
        assert left >= right
    assert CONTROL_SIZE == 36

from ncm_taskbar_lyrics.placement import Rect, place_window, taskbar_from_geometries


def test_bottom_taskbar_centers_above_it():
    screen = Rect(0, 0, 1920, 1080)
    work = Rect(0, 0, 1920, 1040)
    taskbar = taskbar_from_geometries(screen, work)
    assert taskbar.edge == "bottom"
    assert taskbar.thickness == 40
    x, y = place_window(
        taskbar, 300, 36, dock="above", align="center", margin=8, offset_x=0, offset_y=0
    )
    assert x == (1920 - 300) // 2
    assert y == 1040 - 36 - 8


def test_overlay_sits_on_the_taskbar():
    screen = Rect(0, 0, 1920, 1080)
    work = Rect(0, 0, 1920, 1040)
    taskbar = taskbar_from_geometries(screen, work)
    _x, y = place_window(
        taskbar, 300, 36, dock="overlay", align="center", margin=8, offset_x=0, offset_y=0
    )
    assert y == int(1040 + 20 - 18)


def test_left_taskbar_uses_vertical_alignment():
    screen = Rect(0, 0, 1920, 1080)
    work = Rect(62, 0, 1858, 1080)
    taskbar = taskbar_from_geometries(screen, work)
    assert taskbar.edge == "left"
    x, y = place_window(
        taskbar, 300, 40, dock="above", align="center", margin=10, offset_x=0, offset_y=0
    )
    assert x == 62 + 10
    assert y == (1080 - 40) // 2


def test_auto_hide_uses_the_screen_edge():
    screen = Rect(0, 0, 1920, 1080)
    taskbar = taskbar_from_geometries(screen, screen, edge_hint="bottom")
    assert taskbar.auto_hide is True
    _x, y = place_window(
        taskbar, 200, 30, dock="above", align="right", margin=6, offset_x=0, offset_y=4
    )
    assert y == 1080 - 6 - 30 + 4


def test_shadow_inset_moves_the_window_outward():
    screen = Rect(0, 0, 800, 600)
    work = Rect(0, 0, 800, 560)
    taskbar = taskbar_from_geometries(screen, work)
    x, y = place_window(
        taskbar,
        200,
        80,
        dock="above",
        align="center",
        margin=10,
        offset_x=0,
        offset_y=0,
        inset=16,
    )
    card_x = (800 - (200 - 32)) // 2
    card_y = 560 - 10 - (80 - 32)
    assert (x, y) == (card_x - 16, card_y - 16)


from ncm_taskbar_lyrics.placement import gap_on_left_side, place_in_taskbar_gap


def test_gap_on_left_side_is_before_the_icons():
    band = Rect(0, 1528, 2560, 72)
    widgets = Rect(16, 1528, 64, 72)
    icons = Rect(984, 1528, 462, 72)
    tray = Rect(1973, 1528, 587, 72)
    gap = gap_on_left_side(band, [widgets, icons, tray], margin=8)
    assert gap.x == 80 + 8
    assert gap.right == 984 - 8
    assert gap.h == 72


def test_place_in_gap_aligns_to_the_left():
    gap = Rect(88, 1528, 888, 72)
    x, y = place_in_taskbar_gap(gap, 320, 72, align="start")
    assert x == 88
    assert y == 1528

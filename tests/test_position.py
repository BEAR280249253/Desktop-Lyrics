from ncm_taskbar_lyrics.position import PositionClock, TimelineSample


def test_moving_samples_stay_with_the_source():
    clock = PositionClock()
    clock.reset(0.0, 0, True, 180000, sample_pos=0)
    clock.push(TimelineSample(1000, 180000, 0, True), 1.0)
    clock.push(TimelineSample(2000, 180000, 40, True), 2.0)
    assert abs(clock.current_ms(2.05) - 2050) < 80
    assert clock.using_local_clock is False


def test_frozen_position_falls_back_to_local_time():
    clock = PositionClock(frozen_after=2.5)
    clock.reset(0.0, 0, True, 180000, sample_pos=0)
    clock.push(TimelineSample(0, 180000, 0, True), 1.0)
    clock.push(TimelineSample(0, 180000, 0, True), 3.0)
    assert clock.using_local_clock is True
    assert clock.current_ms(3.0) >= 2900


def test_pause_freezes_and_resume_continues():
    clock = PositionClock(frozen_after=2.5)
    clock.reset(0.0, 0, True, 0, sample_pos=0)
    clock.push(TimelineSample(0, 0, 0, True), 3.0)
    assert clock.using_local_clock is True
    playing_at = clock.current_ms(4.0)
    clock.push(TimelineSample(0, 0, 0, False), 4.0)
    assert clock.current_ms(6.0) == playing_at
    clock.push(TimelineSample(0, 0, 0, True), 6.0)
    assert abs(clock.current_ms(7.0) - (playing_at + 1000)) < 150


def test_seek_snaps_to_the_new_position():
    clock = PositionClock()
    clock.reset(0.0, 1000, True, 180000, sample_pos=1000)
    clock.push(TimelineSample(2000, 180000, 0, True), 1.0)
    clock.push(TimelineSample(20000, 180000, 0, True), 2.0)
    assert abs(clock.current_ms(2.0) - 20000) < 50
    assert clock.using_local_clock is False

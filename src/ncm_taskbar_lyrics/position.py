from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TimelineSample:
    position_ms: int
    end_ms: int = 0
    age_ms: int = 0
    playing: bool = False


class PositionClock:
    """Estimate playback position from irregular session samples.

    A healthy source (InfLink-rs, or any player that updates SMTC) moves
    ``position_ms`` as the song plays. The official NetEase client often
    reports a title and then leaves the position at zero. After the
    timeline has been frozen for a few seconds, the clock keeps its own
    time: pause freezes it, resume continues it, and a later jump of the
    reported position snaps back to the source.
    """

    def __init__(self, frozen_after: float = 2.5) -> None:
        self.frozen_after = frozen_after
        self.playing = False
        self.end_ms = 0
        self.using_local_clock = False
        self._pos = 0
        self._mono = 0.0
        self._last_sample_pos: int | None = None
        self._last_move_mono = 0.0
        self._started = False

    def reset(
        self,
        now: float,
        position_ms: int = 0,
        playing: bool = False,
        end_ms: int = 0,
        sample_pos: int | None = None,
    ) -> None:
        self._pos = max(0, position_ms)
        self._mono = now
        self.playing = playing
        self.end_ms = max(0, end_ms)
        self._last_sample_pos = position_ms if sample_pos is None else sample_pos
        self._last_move_mono = now
        self.using_local_clock = False
        self._started = True

    def push(self, sample: TimelineSample, now: float) -> None:
        if not self._started:
            reported = self._reported(sample)
            self.reset(now, reported, sample.playing, sample.end_ms)
            return
        if sample.end_ms > 0:
            self.end_ms = sample.end_ms
        was_playing = self.playing
        reported = self._reported(sample)
        predicted = self.current_ms(now)
        moved = (
            self._last_sample_pos is None
            or abs(sample.position_ms - self._last_sample_pos) >= 80
        )
        if moved:
            self._pos = reported
            self._mono = now
            self._last_sample_pos = sample.position_ms
            self._last_move_mono = now
            self.using_local_clock = False
        elif sample.playing and (now - self._last_move_mono) >= self.frozen_after:
            self.using_local_clock = True

        if not sample.playing:
            self._pos = reported if moved or not self.using_local_clock else predicted
            self._mono = now
        elif not was_playing and not moved:
            # Resume without counting the time spent paused.
            self._mono = now
        self.playing = sample.playing

    def current_ms(self, now: float) -> int:
        if not self.playing:
            position = self._pos
        else:
            position = self._pos + max(0, int(round((now - self._mono) * 1000)))
        if self.end_ms > 0:
            return max(0, min(position, self.end_ms))
        return max(0, position)

    @staticmethod
    def _reported(sample: TimelineSample) -> int:
        age = sample.age_ms if sample.playing else 0
        age = max(0, min(age, 5000))
        return max(0, sample.position_ms + age)

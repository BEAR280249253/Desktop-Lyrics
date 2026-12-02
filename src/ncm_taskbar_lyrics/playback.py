from __future__ import annotations

from .models import LyricDocument, LyricLine, MediaSnapshot, ViewModel
from .position import PositionClock, TimelineSample
from .store import Settings
from .textutil import is_credit_line, song_id_from_genres, source_matches, split_source_patterns


def pick_session(
    snapshots: list[MediaSnapshot],
    *,
    only_netease: bool,
    patterns: tuple[str, ...],
) -> MediaSnapshot | None:
    """Choose which media session drives the bar.

    A playing NetEase session wins. With ``only_netease``, other players are
    ignored even if they own the system default session.
    """

    netease = [item for item in snapshots if source_matches(item.aumid, patterns)]
    others = [item for item in snapshots if item not in netease]

    def playing(items: list[MediaSnapshot]) -> list[MediaSnapshot]:
        return [item for item in items if item.status == "playing" and item.has_track]

    def paused(items: list[MediaSnapshot]) -> list[MediaSnapshot]:
        return [item for item in items if item.status == "paused" and item.title.strip()]

    if only_netease:
        found = playing(netease) or paused(netease)
    else:
        found = playing(netease) or playing(others) or paused(netease) or paused(others)
    return found[0] if found else None


def display_lines(lines: list[LyricLine], skip_credits: bool) -> list[LyricLine]:
    visible = []
    for line in lines:
        if not line.text.strip():
            continue
        if skip_credits and is_credit_line(line.text):
            continue
        visible.append(line)
    return visible


def line_index(lines: list[LyricLine], position_ms: int) -> int | None:
    found = None
    for index, line in enumerate(lines):
        if line.time_ms <= position_ms:
            found = index
        else:
            break
    return found


class PlaybackModel:
    def __init__(self) -> None:
        self.clock = PositionClock()
        self.snapshot: MediaSnapshot | None = None
        self.document: LyricDocument | None = None
        self.phase = "idle"  # idle, loading, ready, missing, error
        self.song_id: str | None = None
        self.identity = ""

    def apply_snapshot(self, snapshot: MediaSnapshot | None, now: float) -> bool:
        """Return True when the track identity changed."""

        if snapshot is None or not snapshot.has_track:
            self.snapshot = snapshot
            self.phase = "idle"
            self.document = None
            self.identity = ""
            self.song_id = None
            self.clock = PositionClock()
            return False
        song_id = song_id_from_genres(snapshot.genres)
        identity = _identity(snapshot, song_id)
        changed = identity != self.identity
        self.snapshot = snapshot
        self.song_id = song_id
        if changed:
            self.identity = identity
            self.document = None
            self.phase = "loading"
            reported_age = snapshot.age_ms if snapshot.playing else 0
            self.clock.reset(
                now,
                max(0, snapshot.position_ms + max(0, min(reported_age, 5000))),
                snapshot.playing,
                snapshot.end_ms,
                sample_pos=snapshot.position_ms,
            )
        else:
            self.clock.push(
                TimelineSample(
                    position_ms=snapshot.position_ms,
                    end_ms=snapshot.end_ms,
                    age_ms=snapshot.age_ms,
                    playing=snapshot.playing,
                ),
                now,
            )
        return changed

    def set_document(self, document: LyricDocument, phase: str) -> None:
        self.document = document
        self.phase = phase

    def view(self, now: float, settings: Settings) -> ViewModel:
        snapshot = self.snapshot
        if snapshot is None or not snapshot.has_track or self.phase == "idle":
            if settings.idle_behavior == "hint":
                return ViewModel(shown=True, primary="未在播放", primary_dim=True, note="等待网易云音乐")
            return ViewModel(shown=False)
        if snapshot.status == "paused" and settings.paused_behavior == "hide":
            return ViewModel(shown=False, title=snapshot.title, artist=snapshot.artist)
        position = self.clock.current_ms(now) + settings.lyric_offset_ms
        progress = None
        duration = snapshot.end_ms or (self.document and _document_duration(self.document)) or 0
        if not duration and self.document is None:
            duration = snapshot.end_ms
        if snapshot.end_ms > 0 and snapshot.clock_reliable:
            progress = max(0.0, min(1.0, position / snapshot.end_ms))
        cover_url = self.document.cover_url if self.document else None
        base = ViewModel(
            shown=True,
            title=snapshot.title,
            artist=snapshot.artist,
            album=snapshot.album or (self.document.album if self.document else ""),
            progress=progress,
            cover_url=cover_url,
            cover_key=self.identity,
            playing=snapshot.playing,
        )
        if not snapshot.clock_reliable:
            base.primary = snapshot.title
            base.primary_dim = True
            base.note = "正在播放（暂未对齐进度）"
            if self.document and self.document.has_lines:
                lines = display_lines(self.document.lines, settings.skip_credits)
                if lines:
                    base.next_line = lines[0].text
            return base
        if self.phase == "loading" or self.document is None:
            base.primary = snapshot.title
            base.primary_dim = True
            base.note = "正在获取歌词…"
            return base
        if self.phase == "error":
            base.primary = snapshot.title
            base.primary_dim = True
            base.note = self.document.message or "歌词暂时获取失败，将自动重试"
            return base
        lines = display_lines(self.document.lines, settings.skip_credits)
        if not lines:
            base.primary = snapshot.title
            base.primary_dim = True
            base.note = self.document.message or "这首歌暂时没有歌词"
            return base
        index = line_index(lines, position)
        if index is None:
            if settings.intro_display == "hide":
                return ViewModel(shown=False, title=snapshot.title, artist=snapshot.artist)
            base.primary = snapshot.title
            base.primary_dim = True
            base.next_line = lines[0].text
            base.note = "前奏"
            return base
        current = lines[index]
        base.primary = current.text
        base.translation = current.translation
        if index + 1 < len(lines):
            base.next_line = lines[index + 1].text
        return base


def _identity(snapshot: MediaSnapshot, song_id: str | None) -> str:
    if song_id:
        return f"id:{song_id}"
    return "|".join(
        (
            snapshot.title.strip().lower(),
            snapshot.artist.strip().lower(),
            snapshot.album.strip().lower(),
        )
    )


def _document_duration(document: LyricDocument) -> int:
    if not document.lines:
        return 0
    return document.lines[-1].time_ms


def patterns_from_settings(settings: Settings) -> tuple[str, ...]:
    return split_source_patterns(settings.source_patterns)


EXIT_GRACE_SEC = 2.0


def follows_netease_lifetime(settings: Settings) -> bool:
    """Visible lyrics should start and quit with official Cloud Music.

    ``launch_on_startup`` starts immediately at logon and wins if both
    options are on: the bar then stays up even after Cloud Music exits.
    """

    return bool(settings.launch_with_netease) and not bool(settings.launch_on_startup)


def visible_app_should_quit(
    settings: Settings,
    netease_running: bool,
    *,
    missing_for: float = 0.0,
    grace_sec: float = EXIT_GRACE_SEC,
) -> bool:
    """Quit the visible app after official Cloud Music has been gone a moment."""

    if not follows_netease_lifetime(settings):
        return False
    if netease_running:
        return False
    return float(missing_for) >= float(grace_sec)


def chip_should_show(show_bar: bool, view_shown: bool) -> bool:
    """Whether the lyric chip should be on screen.

    An explicit hide (idle, pause, or intro) must win even when the chip
    is embedded in the taskbar. The '未在播放' hint still shows because
    that path sets view.shown=True.
    """
    return bool(show_bar and view_shown)

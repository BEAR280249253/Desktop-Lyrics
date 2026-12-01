from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LyricLine:
    time_ms: int
    text: str
    translation: str = ""


@dataclass
class LyricDocument:
    song_id: str | None
    title: str
    artist: str
    album: str
    cover_url: str | None
    lines: list[LyricLine] = field(default_factory=list)
    message: str = ""
    negative: bool = False

    @property
    def has_lines(self) -> bool:
        return any(line.text.strip() for line in self.lines)


@dataclass(frozen=True)
class SongCandidate:
    song_id: str
    title: str
    artists: tuple[str, ...]
    album: str
    duration_ms: int
    cover_url: str | None = None

    @property
    def artist(self) -> str:
        return " / ".join(artist for artist in self.artists if artist)


@dataclass(frozen=True)
class MediaSnapshot:
    """One reading of a system media session. Qt-free."""

    aumid: str
    title: str
    artist: str
    album: str
    genres: tuple[str, ...] = ()
    status: str = "none"  # playing, paused, stopped, closed, opened, changing, none
    position_ms: int = 0
    end_ms: int = 0
    age_ms: int = 0
    thumbnail: bytes | None = None
    error: str = ""
    clock_reliable: bool = True

    @property
    def playing(self) -> bool:
        return self.status == "playing"

    @property
    def has_track(self) -> bool:
        return bool(self.title.strip()) and self.status not in {"none", "stopped", "closed"}


@dataclass
class ViewModel:
    shown: bool
    primary: str = ""
    primary_dim: bool = False
    title: str = ""
    artist: str = ""
    album: str = ""
    translation: str = ""
    next_line: str = ""
    progress: float | None = None
    note: str = ""
    cover_url: str | None = None
    cover_key: str = ""
    playing: bool = False
    liked: bool | None = None

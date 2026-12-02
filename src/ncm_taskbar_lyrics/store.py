from __future__ import annotations

import json
import logging
import os
import sys
import time
from dataclasses import asdict, dataclass, fields
from hashlib import sha1
from pathlib import Path

from .lrc import apply_offset, merge_translation, parse_lrc
from .match import choose_candidate
from .models import LyricDocument, LyricLine, SongCandidate
from .netease import NeteaseClient, NeteaseError
from .textutil import normalize

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
POSITIVE_TTL = 30 * 24 * 3600
NEGATIVE_TTL = 24 * 3600


def config_dir() -> Path:
    override = os.environ.get("NCM_LYRICS_HOME")
    if override:
        path = Path(override)
    elif os.name == "nt":
        root = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        path = Path(root) / "NeteaseTaskbarLyrics"
    else:
        path = Path.home() / ".config" / "NeteaseTaskbarLyrics"
    path.mkdir(parents=True, exist_ok=True)
    return path


def dock_uses_embed(dock: str, platform: str | None = None) -> bool:
    """The lyric chip is always embedded in the Windows taskbar."""
    plat = sys.platform if platform is None else platform
    return plat == "win32"


def dock_choice_for_ui(dock: str) -> str:
    """Settings only offer embed; old above/overlay values map to it."""
    return "taskbar"


def floating_controls_visible(dock: str) -> bool:
    """Floating-bar controls are retired; embed is the only mode."""
    return False


@dataclass
class Settings:
    schema_version: int = SCHEMA_VERSION
    font_family: str = "Microsoft YaHei UI"
    font_size: int = 15
    font_weight: str = "medium"
    letter_spacing: float = 0.4
    text_color: str = "#2A3138"
    secondary_color: str = "#66727C"
    accent_color: str = "#7E95A6"
    background_color: str = "#E7F1F8"
    background_opacity: float = 0.86
    border_opacity: float = 0.92
    corner_radius: int = 12
    padding_x: int = 22
    padding_y: int = 10
    max_width: int = 680
    blur: str = "acrylic"
    horizontal_align: str = "left"
    dock: str = "taskbar"
    margin: int = 10
    offset_x: int = 0
    offset_y: int = 0
    hover_cover: bool = True
    hover_title: bool = True
    hover_artist: bool = True
    hover_album: bool = True
    hover_progress: bool = True
    hover_next_line: bool = True
    hover_translation: bool = True
    always_show_translation: bool = False
    marquee: bool = True
    skip_credits: bool = True
    lyric_offset_ms: int = 0
    intro_display: str = "title"
    idle_behavior: str = "hint"
    paused_behavior: str = "keep"
    only_netease: bool = True
    source_patterns: str = "cloudmusic, netease, 163music"
    click_through: bool = False
    launch_on_startup: bool = False
    launch_with_netease: bool = False
    show_bar: bool = True
    text_color_auto: bool = True
    flyout_pinned: bool = False
    line_spacing: int = 2

    def clamped(self) -> Settings:
        self.font_size = _clamp_int(self.font_size, 11, 32)
        self.line_spacing = _clamp_int(self.line_spacing, 0, 20)
        self.letter_spacing = _clamp_float(self.letter_spacing, -1.5, 6)
        self.background_opacity = _clamp_float(self.background_opacity, 0.2, 1)
        self.border_opacity = _clamp_float(self.border_opacity, 0, 1)
        self.corner_radius = _clamp_int(self.corner_radius, 0, 28)
        self.padding_x = _clamp_int(self.padding_x, 8, 48)
        self.padding_y = _clamp_int(self.padding_y, 4, 28)
        self.max_width = _clamp_int(self.max_width, 240, 1400)
        self.margin = _clamp_int(self.margin, 0, 80)
        self.offset_x = _clamp_int(self.offset_x, -4000, 4000)
        self.offset_y = _clamp_int(self.offset_y, -4000, 4000)
        self.lyric_offset_ms = _clamp_int(self.lyric_offset_ms, -10000, 10000)
        if self.font_weight not in {"normal", "medium", "semibold"}:
            self.font_weight = "medium"
        if self.blur not in {"acrylic", "mica", "solid"}:
            self.blur = "acrylic"
        if self.horizontal_align not in {"left", "center", "right"}:
            self.horizontal_align = "center"
        if self.dock != "taskbar":
            self.dock = "taskbar"
        if self.intro_display not in {"title", "hide"}:
            self.intro_display = "title"
        if self.idle_behavior not in {"hide", "hint"}:
            self.idle_behavior = "hide"
        if self.paused_behavior not in {"keep", "hide"}:
            self.paused_behavior = "keep"
        self.text_color = _color(self.text_color, "#2A3138")
        self.secondary_color = _color(self.secondary_color, "#66727C")
        self.accent_color = _color(self.accent_color, "#7E95A6")
        self.background_color = _color(self.background_color, "#E7F1F8")
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    def update(self, payload: dict) -> None:
        known = {item.name for item in fields(self)}
        for key, value in payload.items():
            if key not in known or key == "schema_version":
                continue
            current = getattr(self, key)
            try:
                if isinstance(current, bool):
                    setattr(self, key, bool(value))
                elif isinstance(current, int) and not isinstance(value, bool):
                    setattr(self, key, int(value))
                elif isinstance(current, float):
                    setattr(self, key, float(value))
                elif isinstance(current, str):
                    setattr(self, key, str(value))
            except (TypeError, ValueError):
                continue
        self.clamped()


def load_settings(path: Path | None = None) -> Settings:
    target = path or (config_dir() / "settings.json")
    settings = Settings()
    if target.is_file():
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                settings.update(payload)
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("设置无法读取，已使用默认值：%s", exc)
    return settings.clamped()


def save_settings(settings: Settings, path: Path | None = None) -> None:
    target = path or (config_dir() / "settings.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(target)


def track_key(title: str, artist: str, song_id: str | None = None) -> str:
    if song_id:
        return f"id:{song_id}"
    return f"{normalize(title)}\n{normalize(artist)}"


class JsonStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: dict = {}
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = loaded
            except (OSError, json.JSONDecodeError):
                self._data = {}

    def get(self, key: str, ttl: float | None = None) -> dict | None:
        item = self._data.get(key)
        if not isinstance(item, dict):
            return None
        saved = item.get("saved_at") or 0
        if ttl is not None and time.time() - float(saved) > ttl:
            return None
        return item

    def put(self, key: str, value: dict) -> None:
        value = dict(value)
        value["saved_at"] = time.time()
        self._data[key] = value
        self._flush()

    def pop(self, key: str) -> None:
        if key in self._data:
            self._data.pop(key, None)
            self._flush()

    def _flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(self._data, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.path)


class OverrideStore:
    def __init__(self, path: Path | None = None) -> None:
        self._store = JsonStore(path or (config_dir() / "overrides.json"))

    def get(self, key: str) -> str | None:
        item = self._store.get(key)
        if not item:
            return None
        song_id = item.get("song_id")
        return str(song_id) if song_id else None

    def set(self, key: str, song_id: str) -> None:
        self._store.put(key, {"song_id": str(song_id)})

    def clear(self, key: str) -> None:
        self._store.pop(key)


class LyricCache:
    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or (config_dir() / "cache")
        self.directory.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> LyricDocument | None:
        path = self._path(key)
        if not path.is_file():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        saved = float(payload.get("saved_at") or 0)
        negative = bool(payload.get("negative"))
        ttl = NEGATIVE_TTL if negative else POSITIVE_TTL
        if time.time() - saved > ttl:
            return None
        lines = [
            LyricLine(
                int(item.get("t") or 0),
                str(item.get("text") or ""),
                str(item.get("trans") or ""),
            )
            for item in payload.get("lines") or []
            if isinstance(item, dict)
        ]
        return LyricDocument(
            song_id=payload.get("song_id"),
            title=str(payload.get("title") or ""),
            artist=str(payload.get("artist") or ""),
            album=str(payload.get("album") or ""),
            cover_url=payload.get("cover_url"),
            lines=lines,
            message=str(payload.get("message") or ""),
            negative=negative,
        )

    def put(self, key: str, document: LyricDocument) -> None:
        payload = {
            "saved_at": time.time(),
            "negative": document.negative or not document.has_lines,
            "song_id": document.song_id,
            "title": document.title,
            "artist": document.artist,
            "album": document.album,
            "cover_url": document.cover_url,
            "message": document.message,
            "lines": [
                {"t": line.time_ms, "text": line.text, "trans": line.translation}
                for line in document.lines
            ],
        }
        path = self._path(key)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)

    def forget(self, key: str) -> None:
        path = self._path(key)
        if path.is_file():
            path.unlink()

    def _path(self, key: str) -> Path:
        digest = sha1(key.encode("utf-8")).hexdigest()
        return self.directory / f"{digest}.json"


class LyricResolver:
    def __init__(
        self,
        client: NeteaseClient | None = None,
        cache: LyricCache | None = None,
        overrides: OverrideStore | None = None,
        official_lyrics=None,
    ) -> None:
        self.client = client or NeteaseClient()
        self.cache = cache or LyricCache()
        self.overrides = overrides or OverrideStore()
        self._official_lyrics = official_lyrics

    def peek(
        self,
        title: str,
        artist: str,
        song_id: str | None,
    ) -> LyricDocument | None:
        chosen_id = self.overrides.get(track_key(title, artist)) or song_id
        return self.cache.get(track_key(title, artist, chosen_id))

    def resolve(
        self,
        title: str,
        artist: str,
        album: str,
        duration_ms: int,
        song_id: str | None,
        *,
        force: bool = False,
    ) -> LyricDocument:
        override_key = track_key(title, artist)
        chosen_id = self.overrides.get(override_key) or song_id
        cache_key = track_key(title, artist, chosen_id)
        if not force:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached
        try:
            document = self._fetch(title, artist, album, duration_ms, chosen_id)
        except NeteaseError as exc:
            log.warning("歌词获取失败：%s", exc)
            return LyricDocument(
                song_id=chosen_id,
                title=title,
                artist=artist,
                album=album,
                cover_url=None,
                message="歌词暂时获取失败，将自动重试",
            )
        self.cache.put(cache_key, document)
        return document

    def remember(self, title: str, artist: str, song_id: str) -> None:
        self.overrides.set(track_key(title, artist), song_id)
        self.cache.forget(track_key(title, artist))
        self.cache.forget(track_key(title, artist, song_id))

    def forget(self, title: str, artist: str, song_id: str | None) -> None:
        key = track_key(title, artist)
        self.overrides.clear(key)
        self.cache.forget(key)
        if song_id:
            self.cache.forget(track_key(title, artist, song_id))
        cached_id = song_id
        if cached_id:
            self.cache.forget(track_key(title, artist, cached_id))

    def search(self, keyword: str) -> list[SongCandidate]:
        return self.client.search(keyword)

    def _fetch(
        self,
        title: str,
        artist: str,
        album: str,
        duration_ms: int,
        song_id: str | None,
    ) -> LyricDocument:
        local = self._read_official_lyrics(title, artist, song_id)
        if local is not None:
            original, translated = local
            document = self._document_from_lyrics(
                original,
                translated,
                song_id=song_id,
                title=title,
                artist=artist,
                album=album,
                cover_url=None,
            )
            if document.has_lines:
                return document
        candidate: SongCandidate | None = None
        if not song_id:
            candidate = self._search_best(title, artist, duration_ms)
            if candidate is None:
                return LyricDocument(
                    song_id=None,
                    title=title,
                    artist=artist,
                    album=album,
                    cover_url=None,
                    message="没有匹配到这首歌的歌词",
                    negative=True,
                )
            song_id = candidate.song_id
        original, translated = self.client.lyric(song_id)
        resolved_title = candidate.title if candidate and candidate.title else title
        resolved_artist = candidate.artist if candidate and candidate.artist else artist
        resolved_album = candidate.album if candidate and candidate.album else album
        cover = candidate.cover_url if candidate else None
        return self._document_from_lyrics(
            original,
            translated,
            song_id=song_id,
            title=resolved_title,
            artist=resolved_artist,
            album=resolved_album,
            cover_url=cover,
        )

    def _read_official_lyrics(
        self,
        title: str,
        artist: str,
        song_id: str | None,
    ) -> tuple[str, str] | None:
        lookup = self._official_lyrics
        if lookup is None:
            from .orpheus_win import read_official_lyric_cache

            lookup = read_official_lyric_cache
        try:
            return lookup(title, artist, song_id)
        except Exception:
            log.debug("读取官方本地歌词缓存失败", exc_info=True)
            return None

    def _document_from_lyrics(
        self,
        original: str,
        translated: str,
        *,
        song_id: str | None,
        title: str,
        artist: str,
        album: str,
        cover_url: str | None,
    ) -> LyricDocument:
        lines, file_offset = parse_lrc(original)
        lines = apply_offset(lines, file_offset)
        lines = merge_translation(lines, translated)
        if not any(line.text.strip() for line in lines):
            return LyricDocument(
                song_id=song_id,
                title=title,
                artist=artist,
                album=album,
                cover_url=cover_url,
                message="这首歌暂时没有歌词",
                negative=True,
            )
        return LyricDocument(
            song_id=song_id,
            title=title,
            artist=artist,
            album=album,
            cover_url=cover_url,
            lines=lines,
        )

    def _search_best(self, title: str, artist: str, duration_ms: int) -> SongCandidate | None:
        queries = []
        if artist.strip():
            queries.append(f"{title} {artist}")
        queries.append(title)
        seen: set[str] = set()
        pooled: list[SongCandidate] = []
        for query in queries:
            for candidate in self.client.search(query):
                if candidate.song_id in seen:
                    continue
                seen.add(candidate.song_id)
                pooled.append(candidate)
            chosen = choose_candidate(pooled, title, artist, duration_ms)
            if chosen is not None:
                return chosen
        return None


def _clamp_int(value: int, low: int, high: int) -> int:
    return max(low, min(int(value), high))


def _clamp_float(value: float, low: float, high: float) -> float:
    return max(low, min(float(value), high))


def _color(value: str, fallback: str) -> str:
    text = (value or "").strip()
    if len(text) == 7 and text.startswith("#"):
        try:
            int(text[1:], 16)
            return text.upper()
        except ValueError:
            return fallback
    return fallback

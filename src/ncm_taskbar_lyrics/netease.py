from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from .models import SongCandidate
from .weapi import encrypt_weapi

log = logging.getLogger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
_HEADERS = {
    "User-Agent": _USER_AGENT,
    "Referer": "https://music.163.com/",
    "Cookie": "os=pc; appver=8.9.75",
}

Fetch = Callable[[str, str, dict | None], dict]


class NeteaseError(RuntimeError):
    pass


def default_fetch(method: str, url: str, body: dict | None = None) -> dict:
    data = None
    headers = dict(_HEADERS)
    if body is not None:
        data = urllib.parse.urlencode(body).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise NeteaseError(f"网易云接口返回 {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise NeteaseError("无法连接网易云音乐歌词接口") from exc
    except json.JSONDecodeError as exc:
        raise NeteaseError("网易云接口返回了无法解析的内容") from exc
    if not isinstance(payload, dict):
        raise NeteaseError("网易云接口返回了意外的内容")
    return payload


class NeteaseClient:
    """Search songs and read synced lyrics from the public web endpoints.

    The plain ``/api`` endpoints are tried first. If they are rejected, the
    same call is repeated with the site's ``weapi`` cipher. No login cookie
    and no API key are required for public lyrics.
    """

    def __init__(self, fetch: Fetch | None = None) -> None:
        self._fetch = fetch or default_fetch

    def search(self, keyword: str, limit: int = 20) -> list[SongCandidate]:
        keyword = keyword.strip()
        if not keyword:
            return []
        query = urllib.parse.urlencode(
            {"s": keyword, "type": 1, "limit": limit, "offset": 0}
        )
        try:
            payload = self._fetch("GET", f"https://music.163.com/api/search/get?{query}", None)
            songs = parse_songs(payload)
            if songs and payload.get("code") in (200, None):
                return songs
        except NeteaseError as exc:
            log.info("普通搜索不可用，改用 weapi：%s", exc)
        payload = self._post_weapi(
            "/weapi/search/get",
            {"s": keyword, "type": 1, "limit": limit, "offset": 0},
        )
        return parse_songs(payload)

    def lyric(self, song_id: str) -> tuple[str, str]:
        url = (
            "https://music.163.com/api/song/lyric"
            f"?id={urllib.parse.quote(str(song_id))}&lv=-1&kv=-1&tv=-1"
        )
        try:
            payload = self._fetch("GET", url, None)
            original, translated = parse_lyric_payload(payload)
            if original:
                return original, translated
        except NeteaseError as exc:
            log.info("普通歌词接口不可用，改用 weapi：%s", exc)
        payload = self._post_weapi(
            "/weapi/song/lyric",
            {"id": song_id, "lv": -1, "kv": -1, "tv": -1},
        )
        return parse_lyric_payload(payload)

    def detail(self, song_id: str) -> SongCandidate | None:
        url = (
            "https://music.163.com/api/song/detail/?id="
            f"{urllib.parse.quote(str(song_id))}&ids=%5B{urllib.parse.quote(str(song_id))}%5D"
        )
        try:
            payload = self._fetch("GET", url, None)
        except NeteaseError as exc:
            log.info("歌曲详情不可用：%s", exc)
            return None
        songs = parse_songs({"result": {"songs": payload.get("songs") or []}, "code": payload.get("code")})
        if songs:
            return songs[0]
        return parse_songs(payload)[0] if parse_songs(payload) else None

    def _post_weapi(self, path: str, payload: dict) -> dict:
        body = encrypt_weapi(payload)
        return self._fetch("POST", "https://music.163.com" + path, body)


def parse_songs(payload: dict) -> list[SongCandidate]:
    result = payload.get("result") if isinstance(payload.get("result"), dict) else payload
    raw_songs = []
    if isinstance(result, dict):
        raw_songs = result.get("songs") or []
    songs: list[SongCandidate] = []
    for raw in raw_songs:
        if not isinstance(raw, dict) or raw.get("id") in (None, ""):
            continue
        artists = _artist_names(raw)
        album, cover = _album(raw)
        duration = raw.get("duration") or raw.get("dt") or 0
        try:
            duration_ms = int(duration)
        except (TypeError, ValueError):
            duration_ms = 0
        songs.append(
            SongCandidate(
                song_id=str(raw.get("id")),
                title=str(raw.get("name") or ""),
                artists=tuple(artists),
                album=album,
                duration_ms=duration_ms,
                cover_url=cover,
            )
        )
    return songs


def parse_lyric_payload(payload: dict) -> tuple[str, str]:
    if payload.get("nolyric") or payload.get("uncollected"):
        return "", ""
    original = _lyric_field(payload.get("lrc"))
    translated = _lyric_field(payload.get("tlyric"))
    return original, translated


def _lyric_field(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("lyric") or "")
    return ""


def _artist_names(raw: dict) -> list[str]:
    source = raw.get("artists") or raw.get("ar") or []
    names = []
    if isinstance(source, list):
        for item in source:
            if isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]))
            elif isinstance(item, str):
                names.append(item)
    return names


def _album(raw: dict) -> tuple[str, str | None]:
    album = raw.get("album") or raw.get("al") or {}
    if not isinstance(album, dict):
        return "", None
    name = str(album.get("name") or "")
    cover = album.get("picUrl") or album.get("blurPicUrl")
    return name, str(cover) if cover else None

from __future__ import annotations

import re

_FEAT = re.compile(r"\s*(?:feat\.?|ft\.?|featuring)\s+.*$", re.IGNORECASE)
_EXTRA = re.compile(r"[（(\[【][^）)\]】]*[）)\]】]")
_PUNCT = re.compile(r"[\s\-_~～·•,，.。!！?？'\"“”‘’()（）\[\]【】/\\|+：:]+")
_ARTIST_SPLIT = re.compile(r"\s*(?:,|，|、|/|&|\|| feat\.? | ft\.? )\s*", re.IGNORECASE)
_CREDIT = re.compile(
    r"^(?:作词|作曲|编曲|制作人|制作|吉他|贝斯|鼓|和声|合声|录音|混音|母带|"
    r"出品|监制|op|sp|词|曲|编|演唱|原唱|封面)\s*[:：]",
    re.IGNORECASE,
)
_WORD_TIME = re.compile(r"<\d+:\d+(?:\.\d+)?>")
_SONG_ID = re.compile(r"NCM[-_: ]?(\d{3,})", re.IGNORECASE)


def normalize(text: str) -> str:
    value = _FEAT.sub("", text or "")
    value = value.strip().lower()
    return _PUNCT.sub("", value)


def strip_extra(title: str) -> str:
    previous = None
    value = title or ""
    while previous != value:
        previous = value
        value = _EXTRA.sub("", value)
    return value.strip()


def artist_tokens(artist: str) -> set[str]:
    tokens = set()
    for part in _ARTIST_SPLIT.split(artist or ""):
        token = normalize(part)
        if token:
            tokens.add(token)
    return tokens


def is_credit_line(text: str) -> bool:
    return bool(_CREDIT.match((text or "").strip()))


def clean_lyric_text(text: str) -> str:
    return _WORD_TIME.sub("", text or "").strip()


def song_id_from_genres(genres: tuple[str, ...] | list[str]) -> str | None:
    for genre in genres:
        match = _SONG_ID.search(genre or "")
        if match:
            return match.group(1)
    return None


def split_source_patterns(value: str) -> tuple[str, ...]:
    parts = [part.strip().lower() for part in (value or "").split(",")]
    return tuple(part for part in parts if part)


def source_matches(aumid: str, patterns: tuple[str, ...]) -> bool:
    haystack = (aumid or "").lower()
    return any(pattern in haystack for pattern in patterns)

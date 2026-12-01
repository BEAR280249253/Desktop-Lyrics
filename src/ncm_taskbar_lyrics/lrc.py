from __future__ import annotations

import re

from .models import LyricLine
from .textutil import clean_lyric_text

_TIME = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
_OFFSET = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
_META = re.compile(r"^\[[a-zA-Z]+:")


def parse_lrc(text: str) -> tuple[list[LyricLine], int]:
    """Parse an LRC document.

    A positive ``[offset:]`` makes each line active earlier. That matches
    the common reading of the tag: a positive value means the lyrics are
    ahead of the music.
    """

    offset = 0
    by_time: dict[int, str] = {}
    for raw in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        offset_match = _OFFSET.fullmatch(line)
        if offset_match:
            offset = int(offset_match.group(1))
            continue
        stamps = list(_TIME.finditer(line))
        if not stamps:
            continue
        body = clean_lyric_text(line[stamps[-1].end() :])
        if _META.match(line) and not body:
            continue
        for stamp in stamps:
            minutes = int(stamp.group(1))
            seconds = float(stamp.group(2))
            at = int(round((minutes * 60 + seconds) * 1000))
            by_time[at] = body
    lines = [LyricLine(at, by_time[at]) for at in sorted(by_time)]
    return lines, offset


def merge_translation(lines: list[LyricLine], translated_text: str) -> list[LyricLine]:
    translated, _offset = parse_lrc(translated_text)
    usable = [line for line in translated if line.text.strip()]
    if not usable:
        return lines
    merged: list[LyricLine] = []
    for line in lines:
        best = ""
        best_distance = 501
        for candidate in usable:
            distance = abs(candidate.time_ms - line.time_ms)
            if distance < best_distance:
                best_distance = distance
                best = candidate.text.strip()
        merged.append(
            LyricLine(line.time_ms, line.text, best if best_distance <= 500 else "")
        )
    return merged


def apply_offset(lines: list[LyricLine], offset_ms: int) -> list[LyricLine]:
    """Shift lines so a positive offset is shown earlier."""

    if not offset_ms:
        return lines
    shifted = [
        LyricLine(max(0, line.time_ms - offset_ms), line.text, line.translation)
        for line in lines
    ]
    shifted.sort(key=lambda line: line.time_ms)
    return shifted

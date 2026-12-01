from __future__ import annotations

from .models import SongCandidate
from .textutil import artist_tokens, normalize, strip_extra

_MARKERS = (
    "dj",
    "伴奏",
    "钢琴",
    "吉他",
    "翻唱",
    "cover",
    "live",
    "remix",
    "纯音乐",
    "instrumental",
    "karaoke",
    "原唱",
    "女声",
    "男声",
    "片段",
)


def _marker_penalty(query_title: str, candidate_title: str) -> int:
    query = query_title.lower()
    candidate = candidate_title.lower()
    penalty = 0
    for marker in _MARKERS:
        if marker in candidate and marker not in query:
            penalty += 18
    return penalty


def score_candidate(
    candidate: SongCandidate,
    title: str,
    artist: str,
    duration_ms: int,
) -> int:
    score = 0
    query_title = normalize(title)
    query_stripped = normalize(strip_extra(title))
    candidate_title = normalize(candidate.title)
    candidate_stripped = normalize(strip_extra(candidate.title))

    if query_title and query_title == candidate_title:
        score += 45
    elif query_stripped and query_stripped == candidate_stripped:
        score += 32
    elif query_stripped and (
        query_stripped in candidate_title or candidate_stripped in query_title
    ):
        score += 16
    else:
        score -= 12

    score -= _marker_penalty(title, candidate.title)

    query_artists = artist_tokens(artist)
    candidate_artists: set[str] = set()
    for name in candidate.artists:
        candidate_artists |= artist_tokens(name)
    if query_artists and candidate_artists:
        if query_artists <= candidate_artists or candidate_artists <= query_artists:
            score += 40
        elif query_artists & candidate_artists:
            score += 22
        else:
            score -= 30

    if duration_ms > 0 and candidate.duration_ms > 0:
        gap = abs(duration_ms - candidate.duration_ms)
        if gap <= 2000:
            score += 30
        elif gap <= 5000:
            score += 16
        elif gap >= 12000:
            score -= 18
    return score


def choose_candidate(
    candidates: list[SongCandidate],
    title: str,
    artist: str,
    duration_ms: int,
) -> SongCandidate | None:
    if not candidates or not title.strip():
        return None
    ranked = sorted(
        candidates,
        key=lambda candidate: (
            score_candidate(candidate, title, artist, duration_ms),
            -_duration_gap(candidate, duration_ms),
        ),
        reverse=True,
    )
    best = ranked[0]
    best_score = score_candidate(best, title, artist, duration_ms)
    second = (
        score_candidate(ranked[1], title, artist, duration_ms) if len(ranked) > 1 else -999
    )
    if best_score >= 70:
        return best
    if best_score >= 50 and best_score - second >= 10:
        return best
    # Title-only sessions still match when the lead is clear, or when the
    # next result is the same song on another album.
    if best_score >= 45 and (best_score - second >= 12 or second >= 45):
        return best
    return None


def _duration_gap(candidate: SongCandidate, duration_ms: int) -> int:
    if duration_ms <= 0 or candidate.duration_ms <= 0:
        return 0
    return abs(duration_ms - candidate.duration_ms)

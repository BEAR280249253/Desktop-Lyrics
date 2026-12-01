from ncm_taskbar_lyrics.match import choose_candidate, score_candidate
from ncm_taskbar_lyrics.models import SongCandidate


def _song(song_id, title, artists, duration, album="专辑"):
    return SongCandidate(song_id, title, tuple(artists), album, duration, None)


def test_official_song_beats_cover():
    cover = _song("1", "晴天 (原唱 周杰伦)", ["RyaVocal"], 270000)
    official = _song("2", "晴天", ["周杰伦"], 269000, "叶惠美")
    chosen = choose_candidate([cover, official], "晴天", "周杰伦", 269000)
    assert chosen is official
    assert score_candidate(official, "晴天", "周杰伦", 269000) > score_candidate(
        cover, "晴天", "周杰伦", 269000
    )


def test_low_confidence_cover_is_rejected():
    cover = _song("1", "晴天 (原唱 周杰伦)", ["RyaVocal"], 270000)
    assert choose_candidate([cover], "晴天", "周杰伦", 269000) is None


def test_exact_title_without_artist_can_match():
    song = _song("9", "夜色", ["云栏"], 180000)
    other = _song("8", "夜色 (DJ版)", ["别人"], 190000)
    chosen = choose_candidate([other, song], "夜色", "", 0)
    assert chosen is song


def test_unrelated_title_is_rejected():
    song = _song("3", "另一首", ["别人"], 200000)
    assert choose_candidate([song], "晴天", "周杰伦", 269000) is None

from ncm_taskbar_lyrics.models import LyricDocument, LyricLine, MediaSnapshot
from ncm_taskbar_lyrics.playback import PlaybackModel, display_lines, pick_session
from ncm_taskbar_lyrics.store import Settings
from ncm_taskbar_lyrics.textutil import is_credit_line, song_id_from_genres


def _snap(**kwargs):
    base = dict(
        aumid="cloudmusic.exe",
        title="窗台",
        artist="云栏",
        album="预览",
        status="playing",
        position_ms=0,
        end_ms=20000,
    )
    base.update(kwargs)
    return MediaSnapshot(**base)


def test_song_id_and_credit_detection():
    assert song_id_from_genres(("Pop", "NCM-186016")) == "186016"
    assert song_id_from_genres(("NCM:42",)) is None or song_id_from_genres(("NCM:421",)) == "421"
    assert is_credit_line("作词 : 云栏")
    assert not is_credit_line("夜色落在窗台上")


def test_pick_session_prefers_playing_netease():
    chrome = _snap(aumid="chrome.exe", title="网页歌", status="playing")
    paused = _snap(status="paused", title="暂停的")
    playing = _snap(title="正在唱")
    chosen = pick_session(
        [chrome, paused, playing],
        only_netease=True,
        patterns=("cloudmusic", "netease"),
    )
    assert chosen.title == "正在唱"
    any_player = pick_session(
        [chrome, paused],
        only_netease=False,
        patterns=("cloudmusic",),
    )
    assert any_player.title == "网页歌"


def test_only_netease_ignores_other_players():
    chrome = _snap(aumid="chrome.exe", title="网页歌", status="playing")
    assert (
        pick_session([chrome], only_netease=True, patterns=("cloudmusic",)) is None
    )


def test_lyrics_follow_position_and_skip_credits():
    model = PlaybackModel()
    model.apply_snapshot(_snap(position_ms=0), 0.0)
    model.set_document(
        LyricDocument(
            song_id="1",
            title="窗台",
            artist="云栏",
            album="预览",
            cover_url=None,
            lines=[
                LyricLine(0, "作词 : 云栏"),
                LyricLine(1000, "夜色落在窗台上"),
                LyricLine(5000, "有人把歌轻轻打开"),
            ],
        ),
        "ready",
    )
    settings = Settings(skip_credits=True)
    assert "作词" not in display_lines(model.document.lines, True)[0].text
    intro = model.view(0.2, settings)
    assert intro.primary == "窗台"
    assert intro.primary_dim is True
    current = model.view(2.0, settings)
    assert current.primary == "夜色落在窗台上"
    assert current.next_line == "有人把歌轻轻打开"
    early = model.view(4.6, Settings(skip_credits=True, lyric_offset_ms=500))
    assert early.primary == "有人把歌轻轻打开"


def test_idle_and_pause_behavior():
    model = PlaybackModel()
    hidden = model.view(0.0, Settings(idle_behavior="hide"))
    assert hidden.shown is False
    model.apply_snapshot(None, 0.0)
    hint = model.view(0.0, Settings(idle_behavior="hint"))
    assert hint.shown is True
    assert hint.primary == "未在播放"
    model.apply_snapshot(_snap(status="paused", position_ms=1000), 1.0)
    model.set_document(
        LyricDocument("1", "窗台", "云栏", "", None, [LyricLine(0, "一句")]),
        "ready",
    )
    assert model.view(1.0, Settings(paused_behavior="hide")).shown is False
    kept = model.view(1.0, Settings(paused_behavior="keep"))
    assert kept.shown is True
    assert kept.primary == "一句"


def test_intro_can_hide_the_bar():
    model = PlaybackModel()
    model.apply_snapshot(_snap(), 0.0)
    model.set_document(
        LyricDocument("1", "窗台", "云栏", "", None, [LyricLine(3000, "第一句")]),
        "ready",
    )
    assert model.view(0.5, Settings(intro_display="hide")).shown is False
    assert model.view(0.5, Settings(intro_display="title")).primary == "窗台"


def test_unreliable_clock_hides_progress_and_keeps_title():
    model = PlaybackModel()
    model.apply_snapshot(_snap(position_ms=200000, end_ms=218000, clock_reliable=False), 0.0)
    model.set_document(
        LyricDocument(
            "1",
            "窗台",
            "云栏",
            "",
            None,
            [LyricLine(1000, "夜色落在窗台上"), LyricLine(5000, "有人把歌轻轻打开")],
        ),
        "ready",
    )
    view = model.view(0.0, Settings())
    assert view.progress is None
    assert view.primary == "窗台"
    assert view.note == "正在播放（暂未对齐进度）"
    assert view.next_line == "夜色落在窗台上"


def test_reliable_clock_still_reports_progress():
    model = PlaybackModel()
    model.apply_snapshot(_snap(position_ms=5000, end_ms=20000, clock_reliable=True), 0.0)
    view = model.view(0.0, Settings())
    assert view.progress == 0.25

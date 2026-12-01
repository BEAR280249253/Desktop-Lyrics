import json
import base64

from ncm_taskbar_lyrics.models import SongCandidate
from ncm_taskbar_lyrics.netease import NeteaseClient, parse_lyric_payload, parse_songs
from ncm_taskbar_lyrics.store import (
    JsonStore,
    LyricCache,
    LyricResolver,
    OverrideStore,
    Settings,
    load_settings,
    save_settings,
)
from ncm_taskbar_lyrics.weapi import encrypt_weapi


def test_weapi_shape():
    payload = encrypt_weapi({"s": "窗台", "type": 1})
    assert set(payload) == {"params", "encSecKey"}
    assert len(payload["encSecKey"]) == 256
    int(payload["encSecKey"], 16)
    base64.b64decode(payload["params"])


def test_parse_legacy_and_detail_shapes():
    legacy = parse_songs(
        {
            "code": 200,
            "result": {
                "songs": [
                    {
                        "id": 7,
                        "name": "窗台",
                        "duration": 180000,
                        "artists": [{"name": "云栏"}],
                        "album": {"name": "预览", "picUrl": "https://example.test/a.jpg"},
                    }
                ]
            },
        }
    )
    assert legacy[0].artist == "云栏"
    assert legacy[0].cover_url.endswith("a.jpg")
    detail = parse_songs(
        {
            "songs": [
                {
                    "id": 8,
                    "name": "窗台",
                    "dt": 1800,
                    "ar": [{"name": "云栏"}, {"name": "另一位"}],
                    "al": {"name": "预览", "picUrl": "https://example.test/b.jpg"},
                }
            ]
        }
    )
    assert detail[0].artists == ("云栏", "另一位")
    assert parse_lyric_payload({"nolyric": True, "lrc": {"lyric": "x"}}) == ("", "")


def test_settings_roundtrip_and_clamps(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(font_size=99, background_opacity=4, blur="nope", text_color="blue")
    settings.clamped()
    assert settings.font_size == 32
    assert settings.background_opacity == 1
    assert settings.blur == "acrylic"
    assert settings.text_color == "#2A3138"
    save_settings(settings, path)
    loaded = load_settings(path)
    loaded.update({"font_family": "测试字体", "unknown": 1, "margin": "12"})
    assert loaded.font_family == "测试字体"
    assert loaded.margin == 12
    assert not hasattr(loaded, "unknown") or "unknown" not in loaded.to_dict()


def test_cache_override_and_resolver(tmp_path):
    calls = {"search": 0, "lyric": 0}

    def fetch(method, url, body):
        if "lyric" in url:
            calls["lyric"] += 1
            lyric = "夜色落在窗台上" if "id=11" in url else "另一首"
            return {"code": 200, "lrc": {"lyric": f"[00:01.00]{lyric}\n"}, "tlyric": {"lyric": ""}}
        if "detail" in url:
            song_id = "99" if "99" in url else "11"
            return {
                "code": 200,
                "songs": [
                    {
                        "id": int(song_id),
                        "name": "窗台",
                        "duration": 180000,
                        "artists": [{"name": "云栏"}],
                        "album": {"name": "预览"},
                    }
                ],
            }
        calls["search"] += 1
        return {
            "code": 200,
            "result": {
                "songs": [
                    {
                        "id": 11,
                        "name": "窗台",
                        "duration": 180000,
                        "artists": [{"name": "云栏"}],
                        "album": {"name": "预览"},
                    },
                    {
                        "id": 12,
                        "name": "窗台 (DJ版)",
                        "duration": 200000,
                        "artists": [{"name": "别人"}],
                        "album": {"name": "混音"},
                    },
                ]
            },
        }

    client = NeteaseClient(fetch)
    cache = LyricCache(tmp_path / "cache")
    overrides = OverrideStore.__new__(OverrideStore)
    overrides._store = JsonStore(tmp_path / "overrides.json")
    resolver = LyricResolver(client, cache, overrides, official_lyrics=lambda *args, **kwargs: None)
    first = resolver.resolve("窗台", "云栏", "", 180000, None)
    assert first.lines[0].text == "夜色落在窗台上"
    assert first.song_id == "11"
    again = resolver.resolve("窗台", "云栏", "", 180000, None)
    assert again.lines[0].text == "夜色落在窗台上"
    assert calls["lyric"] == 1
    resolver.remember("窗台", "云栏", "99")
    forced = resolver.resolve("窗台", "云栏", "", 180000, None, force=True)
    assert forced.song_id == "99"
    assert forced.lines[0].text == "另一首"
    missing = resolver.resolve("完全不存在的歌名甲乙丙", "没有这个人", "", 0, None, force=True)
    assert missing.negative is True


def test_missing_color_auto_and_pin_use_safe_defaults(tmp_path):
    path = tmp_path / "settings.json"
    save_settings(Settings(font_family="SimSun", dock="taskbar"), path)
    payload = path.read_text(encoding="utf-8")
    # Simulate an older file that predates the new fields.
    import json

    data = json.loads(payload)
    data.pop("text_color_auto", None)
    data.pop("flyout_pinned", None)
    data.pop("line_spacing", None)
    path.write_text(json.dumps(data), encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.text_color_auto is True
    assert loaded.flyout_pinned is False
    assert loaded.line_spacing == 2
    assert loaded.font_family == "SimSun"
    assert loaded.text_color == "#2A3138"


def _lyric_client(calls, lyric_text="夜色落在窗台上", translated=""):
    def fetch(method, url, body):
        if "lyric" in url:
            calls["lyric"] = calls.get("lyric", 0) + 1
            return {
                "code": 200,
                "lrc": {"lyric": f"[00:01.00]{lyric_text}\n"},
                "tlyric": {"lyric": translated},
            }
        if "detail" in url:
            calls["detail"] = calls.get("detail", 0) + 1
            return {
                "code": 200,
                "songs": [
                    {
                        "id": 11,
                        "name": "详情标题",
                        "duration": 180000,
                        "artists": [{"name": "详情歌手"}],
                        "album": {"name": "详情专辑", "picUrl": "https://example.test/cover.jpg"},
                    }
                ],
            }
        calls["search"] = calls.get("search", 0) + 1
        raise AssertionError(f"unexpected request {url}")

    return NeteaseClient(fetch)


def test_resolve_skips_detail_when_song_id_known(tmp_path):
    calls = {}
    resolver = LyricResolver(
        _lyric_client(calls),
        LyricCache(tmp_path / "cache"),
        OverrideStore(tmp_path / "overrides.json"),
        official_lyrics=lambda *args, **kwargs: None,
    )
    document = resolver.resolve("窗台", "云栏", "预览", 180000, "11")
    assert document.lines[0].text == "夜色落在窗台上"
    assert document.song_id == "11"
    assert document.title == "窗台"
    assert document.artist == "云栏"
    assert document.album == "预览"
    assert document.cover_url is None
    assert calls.get("lyric") == 1
    assert calls.get("detail", 0) == 0
    assert calls.get("search", 0) == 0


def test_resolve_uses_official_local_cache_before_network(tmp_path):
    calls = {}
    def official(title, artist, song_id):
        calls["official"] = calls.get("official", 0) + 1
        assert title == "窗台"
        assert artist == "云栏"
        assert song_id == "11"
        return ("[00:02.00]来自官方本地缓存\n", "[00:02.00]From the official cache\n")

    resolver = LyricResolver(
        _lyric_client(calls, lyric_text="不该走到网络"),
        LyricCache(tmp_path / "cache"),
        OverrideStore(tmp_path / "overrides.json"),
        official_lyrics=official,
    )
    document = resolver.resolve("窗台", "云栏", "预览", 180000, "11")
    assert document.lines[0].text == "来自官方本地缓存"
    assert document.lines[0].translation == "From the official cache"
    assert document.cover_url is None
    assert calls.get("official") == 1
    assert calls.get("lyric", 0) == 0
    assert calls.get("detail", 0) == 0
    # 30-day cache still wins on a later peek/resolve.
    peeked = resolver.peek("窗台", "云栏", "11")
    assert peeked is not None
    assert peeked.lines[0].text == "来自官方本地缓存"
    again = resolver.resolve("窗台", "云栏", "预览", 180000, "11")
    assert again.lines[0].text == "来自官方本地缓存"
    assert calls.get("official") == 1


def test_resolve_ignores_wrong_track_temp_and_falls_back(tmp_path):
    from ncm_taskbar_lyrics.orpheus_win import official_temp_name, read_official_lyric_cache

    previous = tmp_path / official_temp_name("111")
    previous.write_text(
        json.dumps(
            {
                "code": 200,
                "lrc": {"lyric": "[00:01.12]曾经的我们 - 小阿七\n[00:19.59]下了班回家的仓促\n"},
                "tlyric": {"lyric": ""},
            }
        ),
        encoding="utf-8",
    )
    calls = {}
    resolver = LyricResolver(
        _lyric_client(calls, lyric_text="网络回退歌词"),
        LyricCache(tmp_path / "cache"),
        OverrideStore(tmp_path / "overrides.json"),
        official_lyrics=lambda title, artist, song_id: read_official_lyric_cache(
            title, artist, song_id, temp=tmp_path
        ),
    )
    document = resolver.resolve("Let You Down", "The Material", "What We Are", 223876, "4391095")
    assert document.lines[0].text == "网络回退歌词"
    assert document.song_id == "4391095"
    assert document.title == "Let You Down"
    assert calls.get("lyric") == 1
    assert calls.get("detail", 0) == 0

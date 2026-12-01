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
    resolver = LyricResolver(client, cache, overrides)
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

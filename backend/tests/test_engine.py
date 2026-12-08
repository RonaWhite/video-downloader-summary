"""引擎适配层纯函数测试（不联网）。"""
from __future__ import annotations

import pytest

from app import engine


@pytest.mark.parametrize(
    ("raw", "expected_platform", "expected_url"),
    [
        ("https://www.bilibili.com/video/BV13x41117TL", "bilibili", "https://www.bilibili.com/video/BV13x41117TL"),
        ("https://b23.tv/abc123", "bilibili", "https://b23.tv/abc123"),
        ("https://v.douyin.com/iAbCdEf/", "douyin", "https://v.douyin.com/iAbCdEf/"),
        (
            "https://www.xiaohongshu.com/explore/6411cf99000000001300b6d9?xsec_token=abc",
            "xiaohongshu",
            "https://www.xiaohongshu.com/explore/6411cf99000000001300b6d9?xsec_token=abc",
        ),
        ("https://xhslink.cn/o/8EdAsqD7SKT", "xiaohongshu", "https://xhslink.cn/o/8EdAsqD7SKT"),
        ("https://xhslink.com/o/8EdAsqD7SKT", "xiaohongshu", "https://xhslink.com/o/8EdAsqD7SKT"),
        ("https://www.kuaishou.com/short-video/3xq7mzk2vbd9w4e", "kuaishou", "https://www.kuaishou.com/short-video/3xq7mzk2vbd9w4e"),
        ("https://v.kuaishou.com/JeontTKZ", "kuaishou", "https://v.kuaishou.com/JeontTKZ"),
        ("https://m.gifshow.com/fw/photo/abc123", "kuaishou", "https://m.gifshow.com/fw/photo/abc123"),
    ],
)
def test_normalize_url_accepts_supported_platforms(raw: str, expected_platform: str, expected_url: str) -> None:
    result = engine.normalize_url(raw)
    assert result.platform == expected_platform
    assert result.url == expected_url


@pytest.mark.parametrize(
    "raw",
    [
        "https://www.douyin.com/jingxuan?modal_id=7707972191091413731",
        "https://www.douyin.com/video/7707972191091413731",
        "https://www.douyin.com/share/video/7707972191091413731",
        "https://www.douyin.com/note/7707972191091413731",
        "https://www.iesdouyin.com/share/video/7707972191091413731/",
    ],
)
def test_normalize_url_canonicalizes_douyin_video(raw: str) -> None:
    result = engine.normalize_url(raw)
    assert result.platform == "douyin"
    assert result.url == "https://www.douyin.com/video/7707972191091413731"


@pytest.mark.parametrize(
    ("raw", "expected_platform", "expected_url"),
    [
        (
            "7.43 复制打开抖音，看看【某某的作品】这个视频太有意思了 https://v.douyin.com/iAbCdEf/ 复制此链接，打开Dou音搜索",
            "douyin",
            "https://v.douyin.com/iAbCdEf/",
        ),
        (
            "【标题】超好看的视频 http://xhslink.com/o/8EdAsqD7SKT，快来看",
            "xiaohongshu",
            "http://xhslink.com/o/8EdAsqD7SKT",
        ),
        ("看这个 https://b23.tv/abc123 。", "bilibili", "https://b23.tv/abc123"),
        (
            "分享一个视频 https://www.kuaishou.com/short-video/3xq7mzk2vbd9w4e👍",
            "kuaishou",
            "https://www.kuaishou.com/short-video/3xq7mzk2vbd9w4e",
        ),
    ],
)
def test_normalize_url_extracts_link_from_share_text(raw: str, expected_platform: str, expected_url: str) -> None:
    result = engine.normalize_url(raw)
    assert result.platform == expected_platform
    assert result.url == expected_url


def test_normalize_url_rejects_share_text_without_link() -> None:
    with pytest.raises(engine.InputError) as excinfo:
        engine.normalize_url("这段文字里没有任何链接，只是一段中文说明")
    assert excinfo.value.code == "invalid_url"


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("", "invalid_url"),
        ("   ", "invalid_url"),
        ("ftp://www.bilibili.com/video/BV1", "unsupported_scheme"),
        ("https://user:pass@www.bilibili.com/video/BV1", "invalid_url"),
        ("https://127.0.0.1/video/BV1", "invalid_url"),
        ("https://www.bilibili.com:8080/video/BV1", "invalid_url"),
        ("https://evil.example.com/video/BV1", "unsupported_platform"),
        ("https://www.youtube.com/watch?v=abc", "unsupported_platform"),
        ("https://www.bilibili.com/video/BV 1", "invalid_url"),
    ],
)
def test_normalize_url_rejects_bad_input(raw: str, code: str) -> None:
    with pytest.raises(engine.InputError) as excinfo:
        engine.normalize_url(raw)
    assert excinfo.value.code == code


def _format(fid: str, *, height=None, width=None, vcodec="avc1", acodec="none", tbr=1000, ext="mp4", filesize=None):
    data = {
        "format_id": fid,
        "vcodec": vcodec,
        "acodec": acodec,
        "tbr": tbr,
        "ext": ext,
        "height": height,
    }
    if width is not None:
        data["width"] = width
    if filesize is not None:
        data["filesize"] = filesize
    return data


def test_build_options_aggregates_heights_and_dedupes() -> None:
    info = {
        "formats": [
            _format("137", height=1080, tbr=4000, filesize=40_000_000),
            _format("137b", height=1080, tbr=3000, filesize=30_000_000),
            _format("136", height=720, tbr=2000, filesize=20_000_000),
            _format("16", height=360, tbr=800, filesize=8_000_000),
            _format("140", vcodec="none", acodec="mp4a", tbr=128, ext="m4a", filesize=3_000_000),
        ]
    }
    options = engine.build_options(info)
    video = [item for item in options if item["kind"] == "video"]
    assert [item["id"] for item in video] == ["v-1080", "v-720", "v-360"]
    assert video[0]["approx_size"] == 40_000_000 + 3_000_000
    assert [item["id"] for item in options][-2:] == ["a-original", "a-mp3"]
    assert options[-2]["ext"] == "m4a"


def test_build_options_falls_back_without_heights() -> None:
    options = engine.build_options({"formats": [{"format_id": "x", "vcodec": "h264", "acodec": "aac", "ext": "mp4"}]})
    assert options[0]["id"] == "v-best"


def test_build_options_portrait_uses_short_edge() -> None:
    # 竖屏视频的 height 是长边，画质档应以短边（P）分组，避免把 1080×1920 标成 1920P
    options = engine.build_options(
        {
            "formats": [
                _format("sd", width=720, height=1280, tbr=1500),
                _format("fhd", width=1080, height=1920, tbr=4000),
            ]
        }
    )
    video = [item for item in options if item["kind"] == "video"]
    assert [item["id"] for item in video] == ["v-1080", "v-720"]
    assert video[0]["label"] == "1080P"
    assert video[1]["label"] == "720P"


def test_build_options_marks_merged_only_extract_audio() -> None:
    # 抖音只提供音视频合一格式，没有独立音轨时需要从成品中抽出音频
    options = engine.build_options(
        {"formats": [_format("h264_1080p", height=1080, acodec="aac", tbr=1980)]}
    )
    original = next(item for item in options if item["id"] == "a-original")
    assert original["extract_audio"] is True

    with_audio = engine.build_options(
        {
            "formats": [
                _format("137", height=1080),
                _format("140", vcodec="none", acodec="mp4a", ext="m4a", tbr=128),
            ]
        }
    )
    assert next(item for item in with_audio if item["id"] == "a-original")["extract_audio"] is False


def test_build_analysis_rejects_playlist() -> None:
    with pytest.raises(engine.InputError) as excinfo:
        engine.build_analysis({"id": "x", "_type": "playlist"})
    assert excinfo.value.code == "unsupported_content"


def test_build_analysis_maps_fields() -> None:
    data = engine.build_analysis(
        {
            "id": "BV1",
            "title": "  测试标题  ",
            "uploader": "作者",
            "duration": 61.239,
            "extractor_key": "BiliBili",
            "formats": [_format("80", height=1080)],
        }
    )
    assert data["title"] == "测试标题"
    assert data["duration"] == 61.24
    assert data["extractor"] == "BiliBili"
    assert data["options"][0]["id"] == "v-1080"


def test_format_for_option_whitelist() -> None:
    video = engine.format_for_option({"id": "v-1080", "kind": "video", "height": 1080})
    assert video["format"] == "bv*[height<=1080]+ba/b[height<=1080]/b[width<=1080]"
    assert video["extra"]["merge_output_format"] == "mp4/mkv"

    best = engine.format_for_option({"id": "v-best", "kind": "video"})
    assert best["format"] == "bv*+ba/b"

    original = engine.format_for_option({"id": "a-original", "kind": "audio"})
    assert original["format"] == "bestaudio"
    assert original["postprocessors"] == []

    extracted = engine.format_for_option(
        {"id": "a-original", "kind": "audio", "ext": "m4a", "extract_audio": True}
    )
    assert extracted["format"] == "bestaudio/b"
    assert extracted["postprocessors"] == [
        {"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}
    ]

    mp3 = engine.format_for_option({"id": "a-mp3", "kind": "audio"})
    assert mp3["postprocessors"][0]["key"] == "FFmpegExtractAudio"
    assert mp3["postprocessors"][0]["preferredcodec"] == "mp3"


def test_format_for_option_rejects_unknown() -> None:
    with pytest.raises(engine.InputError):
        engine.format_for_option({"id": "v-999", "kind": "video", "height": None})
    with pytest.raises(engine.InputError):
        engine.format_for_option({"id": "exec", "kind": "video"})

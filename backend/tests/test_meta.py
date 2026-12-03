"""解析元信息与封面代理的纯函数测试（不联网）。"""
from __future__ import annotations

import pytest

from app import engine, thumbnails


def _format(fmt_id: str, **kwargs) -> dict:
    base = {
        "format_id": fmt_id,
        "ext": "mp4",
        "vcodec": "avc1",
        "acodec": "none",
        "height": 720,
        "width": 1280,
        "tbr": 1000,
    }
    base.update(kwargs)
    return base


def test_build_meta_maps_display_fields() -> None:
    meta = engine.build_meta(
        {
            "thumbnail": "https://i0.hdslb.com/bfs/archive/cover.jpg",
            "description": "  一段简介  ",
            "view_count": 12345,
            "like_count": 678,
            "comment_count": 9,
            "upload_date": "20261203",
            "tags": ["学习", "AI", "效率", "", "x", "y", "z", "w", "v", "u", "extra"],
            "channel": "某频道",
            "webpage_url": "https://www.bilibili.com/video/BV1",
        }
    )
    assert meta["thumbnail"] == "https://i0.hdslb.com/bfs/archive/cover.jpg"
    assert meta["description"] == "一段简介"
    assert meta["view_count"] == 12345
    assert meta["upload_date"] == "2026-12-03"
    assert len(meta["tags"]) == 10
    assert "" not in meta["tags"]
    assert meta["channel"] == "某频道"


def test_build_meta_falls_back_to_thumbnail_list_and_timestamp() -> None:
    meta = engine.build_meta(
        {
            "thumbnail": None,
            "thumbnails": [{"url": "not-a-url"}, {"url": "https://p3.douyinpic.com/x.jpeg"}],
            "timestamp": 1796260000,
        }
    )
    assert meta["thumbnail"] == "https://p3.douyinpic.com/x.jpeg"
    assert meta["upload_date"] == "2026-12-03"


def test_build_meta_handles_missing_and_bad_values() -> None:
    meta = engine.build_meta({})
    assert meta == {
        "thumbnail": None,
        "description": None,
        "view_count": None,
        "like_count": None,
        "comment_count": None,
        "upload_date": None,
        "tags": [],
        "channel": None,
        "webpage_url": None,
    }
    bad = engine.build_meta({"view_count": -5, "like_count": True, "description": "   "})
    assert bad["view_count"] is None
    assert bad["like_count"] is None
    assert bad["description"] is None
    # 源站把空简介写成单个标点时按空处理，避免前端渲染一行横线。
    assert engine.build_meta({"description": "-"})["description"] is None
    assert engine.build_meta({"description": "…"})["description"] is None
    assert engine.build_meta({"description": "3.5 分"})["description"] == "3.5 分"


def test_build_analysis_includes_meta() -> None:
    data = engine.build_analysis(
        {
            "id": "BV1",
            "title": "标题",
            "duration": 60,
            "formats": [_format("80", height=1080)],
            "thumbnail": "https://i0.hdslb.com/a.jpg",
            "description": "简介内容",
            "view_count": 100,
        }
    )
    assert data["meta"]["thumbnail"] == "https://i0.hdslb.com/a.jpg"
    assert data["meta"]["description"] == "简介内容"
    assert data["meta"]["view_count"] == 100


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://i0.hdslb.com/bfs/archive/a.jpg", True),
        ("https://p3.douyinpic.com/x.jpeg", True),
        ("https://sns-img.xhscdn.com/a.jpg", True),
        ("https://p1.a.kwimgs.com/a.jpg", True),
        ("https://evil.example.com/a.jpg", False),
        ("http://127.0.0.1/a.jpg", False),
        ("https://hdslb.com.evil.com/a.jpg", False),
        ("file:///etc/passwd", False),
        ("", False),
    ],
)
def test_thumbnail_validate(url: str, ok: bool) -> None:
    if ok:
        assert thumbnails.validate(url) == url
    else:
        with pytest.raises(thumbnails.ThumbnailError):
            thumbnails.validate(url)


def test_thumbnail_cache_path_is_stable_and_safe(tmp_path) -> None:
    url = "https://i0.hdslb.com/a.jpg"
    first = thumbnails.cache_path(tmp_path, "an_abc/../x", url)
    second = thumbnails.cache_path(tmp_path, "an_abc/../x", url)
    assert first == second
    assert first.parent == tmp_path / "thumbnails"
    assert "/" not in first.name and ".." not in first.name


def test_thumbnail_guess_mime(tmp_path) -> None:
    png = tmp_path / "a.bin"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 8)
    assert thumbnails.guess_mime(png) == "image/png"
    jpg = tmp_path / "b.bin"
    jpg.write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 8)
    assert thumbnails.guess_mime(jpg) == "image/jpeg"
    webp = tmp_path / "c.bin"
    webp.write_bytes(b"RIFF\x00\x00\x00\x00WEBPVP8 ")
    assert thumbnails.guess_mime(webp) == "image/webp"

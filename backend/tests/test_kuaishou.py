"""快手提取器纯函数测试（不联网）。

只验证 SSR HTML 解析逻辑：从 `adaptationSet` 的 representation 对象提取直链并
映射为 yt-dlp format 字典。样本结构来自对真实分享页的反向解析。
"""
from __future__ import annotations

from yt_dlp_plugins.extractor.kuaishou import _build_format, _extract_representations


def _rep(**overrides):
    data = {
        "hidden": False,
        "backupUrl": ["https://tx.kuaishou.com/backup.mp4?tt=v6HighV5"],
        "url": "https://tx.kuaishou.com/v.mp4?tt=v6HighV5&clientCacheKey=x",
        "width": 720,
        "height": 1280,
        "videoCodec": "hevc",
        "fileSize": 12345678,
        "avgBitrate": 1234567,
        "quality": 10,
        "qualityType": "720p",
        "qualityLabel": "高清",
    }
    data.update(overrides)
    return data


def _page(representations):
    import json

    inner = ",".join(
        json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in representations
    )
    # 复刻真实分享页的 adaptationSet 外框，中间夹进 representation 数组
    return (
        '{"type":"dash","adaptationSet":[{"representation":['
        + inner
        + ']}],"caption":"测试标题","userName":"测试作者","duration":20465,"timestamp":1700000000}'
    )


def test_extract_representations_finds_all() -> None:
    reps = [_rep(), _rep(url="https://tx.kuaishou.com/u.mp4?tt=v6UltraV5", width=1080, height=1920)]
    found = _extract_representations(_page(reps))
    assert len(found) == 2
    assert found[0]["height"] == 1280
    assert found[1]["height"] == 1920


def test_extract_representations_empty_page() -> None:
    assert _extract_representations("<html>no data</html>") == []


def test_build_format_maps_fields() -> None:
    fmt = _build_format(_rep())
    assert fmt is not None
    assert fmt["url"].startswith("https://tx.kuaishou.com/")
    assert fmt["ext"] == "mp4"
    assert fmt["width"] == 720
    assert fmt["height"] == 1280
    assert fmt["vcodec"] == "h265"
    assert fmt["acodec"] == "aac"
    assert fmt["filesize"] == 12345678
    assert fmt["tbr"] == 1234567
    assert fmt["format_note"] == "高清"
    assert fmt["tt"] == "v6HighV5"


def test_build_format_rejects_non_mp4() -> None:
    assert _build_format(_rep(url="https://tx.kuaishou.com/v.m3u8")) is None
    assert _build_format(_rep(url=None)) is None


def test_build_format_maps_avc_to_h264() -> None:
    fmt = _build_format(_rep(url="https://tx.kuaishou.com/v.mp4?tt=b", videoCodec="avc"))
    assert fmt["vcodec"] == "h264"
    assert fmt["tt"] == "b"

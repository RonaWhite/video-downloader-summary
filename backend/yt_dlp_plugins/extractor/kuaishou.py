"""快手（Kuaishou）提取器插件（yt-dlp 官方插件机制，零修改上游源码）。

背景：
yt-dlp 没有内置快手提取器（2026-11 实测，官方 issue #14024 亦确认）。快手
App 分享短链与网页分享页走 SSR：分享页 HTML 的 `adaptationSet` 结构里直接内联了
各档 mp4 直链，无需登录、零用户 Cookie。

做法：
用 iPhone Safari UA 抓分享页（其它 UA 有时拿不到含直链的 SSR 页面），解析
`adaptationSet` 里每个 `representation` 的真实 url / width / height / videoCodec /
fileSize / qualityType，组装成 formats。标题取 `caption`、作者取 `userName`、
时长取 photo 的 `duration`（毫秒）。

风险：
快手分享链接有时效、页面结构与直链命名随时会变（实测已从旧的 hd15 演进为
b / v6HighV5 / v6UltraV5）。解析失败时如实抛错，不伪造成功。

参考：zyipeng/video-downloader（MIT）的 download-kuaishou.sh 思路。
"""
from __future__ import annotations

import json
import re
from typing import Any

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError

__all__ = ["KuaishouIE"]

_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1"
)

_VCODEC_MAP = {"avc": "h264", "h264": "h264", "hevc": "h265", "h265": "h265", "av01": "av1"}


def _extract_representations(page: str) -> list[dict[str, Any]]:
    """从分享页 HTML 中提取 adaptationSet 里的每个 representation 对象。"""
    out: list[dict[str, Any]] = []
    marker = '{"hidden":false,"backupUrl":['
    start = 0
    while True:
        i = page.find(marker, start)
        if i < 0:
            break
        depth = 0
        j = i
        while j < len(page):
            ch = page[j]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        try:
            out.append(json.loads(page[i : j + 1]))
        except json.JSONDecodeError:
            pass
        start = j + 1
    return out


def _build_format(rep: dict[str, Any]) -> dict[str, Any] | None:
    """把一个 representation 映射为 yt-dlp format 字典；无可用直链时返回 None。"""
    url = rep.get("url")
    if not isinstance(url, str) or ".mp4" not in url:
        return None
    width = rep.get("width")
    height = rep.get("height")
    tt = re.search(r"[?&]tt=([^&\"']+)", url)
    raw_codec = (rep.get("videoCodec") or "").lower()
    return {
        "url": url,
        "ext": "mp4",
        "width": width if isinstance(width, int) else None,
        "height": height if isinstance(height, int) else None,
        "vcodec": _VCODEC_MAP.get(raw_codec),
        "acodec": "aac",
        "tbr": rep.get("avgBitrate") or rep.get("maxBitrate"),
        "filesize": rep.get("fileSize"),
        "quality": rep.get("quality"),
        "format_note": rep.get("qualityLabel") or rep.get("qualityType"),
        "tt": tt.group(1) if tt else None,
    }


class KuaishouIE(InfoExtractor):
    IE_NAME = "kuaishou"
    _VALID_URL = (
        r"https?://(?:www\.|m\.)?(?:"
        r"kuaishou\.com/(?:short-video|f)/"
        r"|v\.kuaishou\.com/"
        r"|gifshow\.com/fw/photo/"
        r")(?P<id>[\w-]+)"
    )
    _TESTS = [{"url": "https://v.kuaishou.com/JeontTKZ", "only_matching": True}]

    def _real_extract(self, url: str) -> dict[str, Any]:
        video_id = self._match_id(url)
        page = self._download_webpage(
            url,
            video_id,
            headers={"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9"},
        )

        caption = self._search_regex(
            r'"caption":"((?:[^"\\]|\\.)*)"', page, "title", default=None
        )
        uploader = self._search_regex(
            r'"userName":"((?:[^"\\]|\\.)*)"', page, "uploader", default=None
        )
        # photo 对象的字段顺序在每次请求间会变（duration 后可能跟 timestamp 或
        # userName），而 adaptationSet 是机器生成的 DASH 结构、字段序稳定，故从这里取。
        duration_ms = self._search_regex(
            r'"adaptationSet":\[\{"duration":(\d+)', page, "duration", default=None
        )
        photo_id = self._search_regex(
            r'"photoId":"?(\d+)"?', page, "photo_id", default=None
        )

        formats: list[dict[str, Any]] = []
        for index, rep in enumerate(_extract_representations(page)):
            fmt = _build_format(rep)
            if fmt is None:
                continue
            fmt["format_id"] = f"ks-{index}-{fmt.pop('tt') or 'mp4'}"
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "快手页面未返回可下载的视频直链，链接可能已过期或触发风控",
                expected=True,
            )

        duration = None
        if duration_ms:
            try:
                duration = round(int(duration_ms) / 1000.0, 2)
            except ValueError:
                duration = None

        title = caption
        if title:
            try:
                title = json.loads(f'"{title}"')
            except (json.JSONDecodeError, ValueError):
                pass
        uploader_name = uploader
        if uploader_name:
            try:
                uploader_name = json.loads(f'"{uploader_name}"')
            except (json.JSONDecodeError, ValueError):
                pass

        return {
            "id": photo_id or video_id,
            "title": title or None,
            "uploader": uploader_name or None,
            "duration": duration,
            "formats": formats,
            "extractor_key": "Kuaishou",
            "extractor": "kuaishou",
        }

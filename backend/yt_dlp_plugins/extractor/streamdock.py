"""抖音提取器插件（yt-dlp 官方插件机制，零修改上游源码）。

背景：
抖音网页版详情接口 `/aweme/v1/web/aweme/detail/` 要求带有浏览器生成的签名参数
（UIFID / a_bogus 等）。匿名直接请求会返回 403，上游 `DouyinIE` 因此抛出
"Fresh cookies (not necessarily logged in) are needed"。

做法：
让真实浏览器（本机 Chrome / Edge，访客会话）打开视频页，截获页面**自身**发出的
详情接口响应，再交给上游 `TikTokBaseIE._parse_aweme_video_app` 解析成 formats。
这样得到的会话 Cookie 由抖音主动下发给访客，不使用、不读取任何用户登录态。

升级兼容：插件通过 `yt_dlp_plugins.extractor` 命名空间注册，优先级高于内置
`DouyinIE`，升级 yt-dlp 无需改动本文件以外的任何上游代码。
"""
from __future__ import annotations

import os
import time
from typing import Any

from yt_dlp.extractor.tiktok import DouyinIE as _DouyinIEBase
from yt_dlp.utils import ExtractorError

__all__ = ["DouyinIE"]

_DETAIL_PATH = "/aweme/v1/web/aweme/detail/"
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_GOTO_TIMEOUT_MS = 25_000
_DETAIL_WAIT_SECONDS = 25.0
_POLL_MS = 250
_LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled"]


def _launch_browser(playwright: Any) -> Any:
    """优先复用本机已安装的浏览器，最后回退到 Playwright 自带的 Chromium。"""
    candidates: list[str | None] = []
    env_channel = os.environ.get("STREAMDOCK_BROWSER_CHANNEL")
    if env_channel:
        candidates.append(env_channel)
    candidates.extend(("chrome", "msedge", None))

    errors: list[str] = []
    for channel in candidates:
        kwargs: dict[str, Any] = {"headless": True, "args": _LAUNCH_ARGS}
        if channel:
            kwargs["channel"] = channel
        try:
            return playwright.chromium.launch(**kwargs)
        except Exception as exc:  # 未安装该浏览器或版本不兼容
            errors.append(f"{channel or 'bundled'}: {exc}")
    raise RuntimeError(
        "未找到可用的浏览器。请安装 Chrome / Edge，或执行 playwright install chromium。"
        f"（已尝试：{'; '.join(errors)}）"
    )


def _capture_aweme_detail(video_id: str) -> dict[str, Any]:
    """用访客浏览器会话截获抖音页面自身请求的视频详情。"""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # 依赖缺失时给出可执行的修复指令
        raise RuntimeError("缺少 playwright，请执行 pip install playwright") from exc

    captured: dict[str, Any] = {}

    with sync_playwright() as playwright:
        browser = _launch_browser(playwright)
        try:
            context = browser.new_context(
                user_agent=_UA,
                viewport={"width": 1280, "height": 800},
                locale="zh-CN",
            )

            def on_response(response: Any) -> None:
                if captured or _DETAIL_PATH not in response.url:
                    return
                try:
                    payload = response.json()
                except Exception:
                    return
                detail = (payload or {}).get("aweme_detail")
                if isinstance(detail, dict) and detail.get("aweme_id"):
                    captured["detail"] = detail

            page = context.new_page()
            page.on("response", on_response)
            try:
                page.goto(
                    f"https://www.douyin.com/video/{video_id}",
                    wait_until="domcontentloaded",
                    timeout=_GOTO_TIMEOUT_MS,
                )
            except Exception:
                # 跳转超时不致命，详情接口可能已经返回
                pass

            deadline = time.monotonic() + _DETAIL_WAIT_SECONDS
            while not captured and time.monotonic() < deadline:
                page.wait_for_timeout(_POLL_MS)
            context.close()
        finally:
            browser.close()

    detail = captured.get("detail")
    if not detail:
        raise RuntimeError("抖音页面未返回视频详情，可能触发了风控验证")
    return detail


class DouyinIE(_DouyinIEBase):
    """替代内置 DouyinIE：用访客浏览器会话获取 aweme_detail。"""

    def _get_subtitles(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        # 字幕需要额外的签名请求，且不属于本应用的功能，跳过以避免拖慢解析
        return {}

    def _real_extract(self, url: str) -> dict[str, Any]:
        video_id = self._match_id(url)
        self.to_screen(f"[douyin] 使用访客浏览器会话获取 {video_id} 的视频详情")
        try:
            detail = _capture_aweme_detail(video_id)
        except Exception as exc:
            raise ExtractorError(f"抖音视频详情获取失败：{exc}", expected=True) from exc
        if str(detail.get("aweme_id")) != video_id:
            raise ExtractorError("抖音返回的视频与请求的视频不一致", expected=True)

        info = self._parse_aweme_video_app(detail)
        if not info.get("formats"):
            raise ExtractorError("该抖音内容不包含可下载的视频", expected=True)
        # 媒体 CDN 对缺少 Referer 的请求更严格，补齐浏览器同源头
        info["http_headers"] = {"User-Agent": _UA, "Referer": "https://www.douyin.com/"}
        return info

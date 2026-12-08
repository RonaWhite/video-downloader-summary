"""yt-dlp 薄适配层。

只使用上游公共能力：URL 校验、解析结果到选项的映射、服务端格式参数生成。
这里不发起网络请求，便于单元测试。
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

PLATFORMS: dict[str, dict[str, Any]] = {
    "bilibili": {
        "label": "哔哩哔哩",
        "hosts": ("bilibili.com", "b23.tv"),
        "hint": "支持 bilibili.com/video/BV… 与 b23.tv 分享短链",
    },
    "douyin": {
        "label": "抖音",
        "hosts": ("douyin.com", "v.douyin.com", "iesdouyin.com"),
        "hint": "支持 douyin.com/video/…、精选页 modal_id 链接与 v.douyin.com 分享短链",
    },
    "xiaohongshu": {
        "label": "小红书",
        "hosts": ("xiaohongshu.com", "xhslink.com", "xhslink.cn"),
        "hint": "支持 xiaohongshu.com 笔记页与 xhslink.com / xhslink.cn 分享短链",
    },
    "kuaishou": {
        "label": "快手",
        "hosts": ("kuaishou.com", "gifshow.com"),
        "hint": "支持 kuaishou.com / v.kuaishou.com 分享链接与 gifshow.com 相册短链",
    },
}

SITE_LABELS = {key: value["label"] for key, value in PLATFORMS.items()}

_SAFE_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9\-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9\-]*[a-z0-9])?)+$")
_DOUYIN_VIDEO_PATH_RE = re.compile(r"^/(?:video|share/video|note)/(\d{6,})/?$")
_URL_START_RE = re.compile(r"https?://", re.IGNORECASE)
# 分享文案里紧跟在链接后面的标点，取链接时要剪掉
_URL_TRAILING_PUNCT = ".,;:!?'\"`)]<>"
_MAX_RAW_INPUT = 8192
_MAX_URL = 2048


def _douyin_video_id(path: str, query: str) -> str | None:
    """从抖音页面路径或 modal_id 查询参数中取出视频 ID。"""
    match = _DOUYIN_VIDEO_PATH_RE.match(path)
    if match:
        return match.group(1)
    for chunk in query.split("&"):
        key, _, value = chunk.partition("=")
        if key == "modal_id" and value.isdigit() and len(value) >= 6:
            return value
    return None


class InputError(ValueError):
    """用户输入不合法。"""

    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class NormalizedUrl:
    url: str
    platform: str


def platform_of(host: str) -> str | None:
    host = host.lower().rstrip(".")
    for key, meta in PLATFORMS.items():
        for suffix in meta["hosts"]:
            if host == suffix or host.endswith("." + suffix):
                return key
    return None


def _extract_first_url(text: str) -> str | None:
    """从分享文案里取出第一条 http(s) 链接。

    手机端「分享 → 复制链接」常常把标题、口令、说明一起复制进来，
    真正的链接被夹在中文和空格之间，这里只保留那段可见的 ASCII 链接。
    """
    match = _URL_START_RE.search(text)
    if not match:
        return None
    end = match.start()
    while end < len(text):
        ch = text[end]
        # 空白、控制字符、非 ASCII（中文/全角标点/表情）都视为链接结束
        if ch.isspace() or ord(ch) < 33 or ord(ch) > 126:
            break
        end += 1
    candidate = text[match.start():end]
    stripped = candidate.rstrip(_URL_TRAILING_PUNCT)
    # 只剩 "https://" 这种没有主机的片段就当没找到
    if len(stripped) <= len(match.group(0)):
        return None
    return stripped


def normalize_url(raw: str) -> NormalizedUrl:
    text = (raw or "").strip()
    if not text:
        raise InputError("invalid_url", "请输入视频链接")
    if len(text) > _MAX_RAW_INPUT:
        raise InputError("invalid_url", "链接过长")

    # 带中文/全角标点/表情的输入基本可以确定是分享文案，先尝试取出其中的链接。
    # 纯 ASCII 的输入保持原样校验，避免把「链接里手滑打了空格」当成分享文案放过。
    share_text = any(ord(ch) > 126 for ch in text)
    extracted = _extract_first_url(text) if share_text else None
    if extracted is not None:
        text = extracted
    elif share_text:
        raise InputError("invalid_url", "没有在粘贴的内容里找到链接，请确认包含 https:// 开头的地址")

    if len(text) > _MAX_URL:
        raise InputError("invalid_url", "链接过长")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise InputError("invalid_url", "链接中不能包含空白或控制字符")

    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise InputError("invalid_url", "链接主机或端口无效") from None
    if parts.scheme not in ("http", "https"):
        raise InputError("unsupported_scheme", "仅支持 http/https 链接")
    if parts.username or parts.password:
        raise InputError("invalid_url", "链接不能包含登录信息")
    try:
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        raise InputError("invalid_url", "链接主机无效") from None
    if not host:
        raise InputError("invalid_url", "链接缺少主机名")
    if port is not None and port not in (80, 443):
        raise InputError("invalid_url", "不支持的端口")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise InputError("invalid_url", "不接受 IP 地址链接")
    if not _SAFE_HOST_RE.match(host):
        raise InputError("invalid_url", "链接主机格式无效")

    platform = platform_of(host)
    if platform is None:
        raise InputError(
            "unsupported_platform",
            "目前仅支持哔哩哔哩、抖音、小红书、快手的视频链接",
        )

    path = parts.path or "/"
    if platform == "douyin":
        video_id = _douyin_video_id(path, parts.query)
        if video_id:
            # 精选页 modal_id、分享页与 iesdouyin 分享地址统一为可解析的规范地址
            return NormalizedUrl(f"https://www.douyin.com/video/{video_id}", platform)

    normalized = f"{parts.scheme}://{host}{path}"
    if parts.query:
        normalized += "?" + parts.query
    return NormalizedUrl(normalized, platform)


def _is_video_format(fmt: dict[str, Any]) -> bool:
    vcodec = fmt.get("vcodec")
    return vcodec not in (None, "none")


def _is_audio_format(fmt: dict[str, Any]) -> bool:
    acodec = fmt.get("acodec")
    has_video = _is_video_format(fmt)
    return acodec not in (None, "none") and not has_video


def _best_by_height(formats: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    picked: dict[int, dict[str, Any]] = {}
    for fmt in formats:
        if not _is_video_format(fmt):
            continue
        height = fmt.get("height")
        if not isinstance(height, int) or height <= 0:
            continue
        width = fmt.get("width")
        if isinstance(width, int) and width > 0:
            height = min(width, height)
        score = (fmt.get("tbr") or 0, 1 if fmt.get("ext") == "mp4" else 0)
        current = picked.get(height)
        if current is None:
            picked[height] = fmt
            continue
        current_score = (current.get("tbr") or 0, 1 if current.get("ext") == "mp4" else 0)
        if score > current_score:
            picked[height] = fmt
    return picked


def _size_of(fmt: dict[str, Any]) -> int | None:
    for key in ("filesize", "filesize_approx"):
        value = fmt.get(key)
        if isinstance(value, int) and value > 0:
            return value
    return None


def build_options(info: dict[str, Any]) -> list[dict[str, Any]]:
    """把 yt-dlp 的信息字典转换为服务端白名单选项。"""
    formats = [f for f in (info.get("formats") or []) if isinstance(f, dict)]
    audio_formats = [f for f in formats if _is_audio_format(f)]
    best_audio = max(audio_formats, key=lambda f: f.get("abr") or f.get("tbr") or 0) if audio_formats else None
    audio_size = _size_of(best_audio) if best_audio else None

    options: list[dict[str, Any]] = []
    heights = _best_by_height(formats)
    for height in sorted(heights, reverse=True)[:6]:
        fmt = heights[height]
        video_size = _size_of(fmt)
        if video_size and audio_size:
            approx = video_size + audio_size
        elif video_size:
            # 音视频合一格式的体积已包含音轨（如抖音）
            approx = video_size
        else:
            approx = None
        options.append(
            {
                "id": f"v-{height}",
                "kind": "video",
                "label": f"{height}P",
                "height": height,
                "ext": "mp4",
                "approx_size": approx,
                "note": "不超过该分辨率的最高可用画质，分轨时自动合并",
                "source_ext": fmt.get("ext"),
            }
        )
    if not options:
        options.append(
            {
                "id": "v-best",
                "kind": "video",
                "label": "最佳画质",
                "height": None,
                "ext": "mp4",
                "approx_size": None,
                "note": "来源未提供分辨率信息，按引擎默认最佳画质下载",
                "source_ext": None,
            }
        )

    options.append(
        {
            "id": "a-original",
            "kind": "audio",
            "label": "原始音频",
            "height": None,
            "ext": (best_audio or {}).get("ext") or "m4a",
            "approx_size": audio_size,
            "note": "保留源音频编码，不重新压缩",
            "source_ext": (best_audio or {}).get("ext"),
            # 部分平台（如抖音）只提供音视频合一的格式，需要从成品中抽出音轨
            "extract_audio": best_audio is None,
        }
    )
    options.append(
        {
            "id": "a-mp3",
            "kind": "audio",
            "label": "MP3 · 192kbps",
            "height": None,
            "ext": "mp3",
            "approx_size": None,
            "note": "使用 FFmpeg 转码为 MP3",
            "source_ext": None,
        }
    )
    return options


def _count_of(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, float) and value >= 0:
        return int(value)
    return None


def _upload_date(info: dict[str, Any]) -> str | None:
    raw = info.get("upload_date")
    if isinstance(raw, str) and len(raw) == 8 and raw.isdigit():
        return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
    stamp = info.get("timestamp") or info.get("release_timestamp")
    if isinstance(stamp, (int, float)) and stamp > 0:
        try:
            return datetime.fromtimestamp(float(stamp), tz=timezone.utc).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            return None
    return None


def build_meta(info: dict[str, Any]) -> dict[str, Any]:
    """解析额外的展示信息：封面、简介、互动数据、发布时间、标签。

    只取白名单字段并做长度裁剪；封面仅保存源地址，由服务端代理拉取后本地缓存，
    前端永远不直接访问源站（既避免防盗链，也不放宽 CSP）。
    """
    thumbnail = info.get("thumbnail")
    if not isinstance(thumbnail, str) or not thumbnail.startswith(("http://", "https://")):
        thumbnail = None
        for item in info.get("thumbnails") or []:
            if isinstance(item, dict) and isinstance(item.get("url"), str):
                if item["url"].startswith(("http://", "https://")):
                    thumbnail = item["url"]
    description = info.get("description")
    if isinstance(description, str):
        description = description.strip()[:1000] or None
        # 源站把空简介写成单个标点（B 站常见 "-"），按空处理，免得前端渲染一行横线。
        if description and not any(ch.isalnum() for ch in description):
            description = None
    else:
        description = None
    tags = [str(tag).strip() for tag in (info.get("tags") or []) if str(tag).strip()][:10]
    return {
        "thumbnail": thumbnail,
        "description": description,
        "view_count": _count_of(info.get("view_count")),
        "like_count": _count_of(info.get("like_count")),
        "comment_count": _count_of(info.get("comment_count")),
        "upload_date": _upload_date(info),
        "tags": tags,
        "channel": (info.get("channel") or info.get("uploader") or "")[:200] or None,
        "webpage_url": (info.get("webpage_url") or "")[:2048] or None,
    }


def build_analysis(info: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(info, dict) or not info.get("id"):
        raise InputError("extract_failed", "未能从该链接解析到视频信息", retryable=True)
    if info.get("_type", "video") not in ("video", None):
        raise InputError("unsupported_content", "暂不支持播放列表或合集，请提交单个视频链接")
    options = build_options(info)
    title = (info.get("title") or "").strip() or "未命名视频"
    return {
        "title": title[:300],
        "uploader": (info.get("uploader") or info.get("channel") or "")[:200] or None,
        "duration": round(float(info["duration"]), 2) if info.get("duration") else None,
        "extractor": (info.get("extractor_key") or info.get("extractor") or "")[:80] or None,
        "options": options,
        "meta": build_meta(info),
    }


def format_for_option(option: dict[str, Any]) -> dict[str, Any]:
    """由服务端存储的选项生成白名单 yt-dlp 参数。"""
    option_id = option.get("id", "")
    kind = option.get("kind")
    extra: dict[str, Any] = {}
    postprocessors: list[dict[str, Any]] = []

    if option_id == "v-best":
        selector = "bv*+ba/b"
    elif kind == "video":
        height = option.get("height")
        if not isinstance(height, int) or height <= 0:
            raise InputError("invalid_option", "画质选项无效")
        selector = f"bv*[height<={height}]+ba/b[height<={height}]/b[width<={height}]"
        extra["merge_output_format"] = "mp4/mkv"
    elif option_id == "a-original":
        if option.get("extract_audio"):
            selector = "bestaudio/b"
            postprocessors.append(
                {"key": "FFmpegExtractAudio", "preferredcodec": (option.get("ext") or "m4a")}
            )
        else:
            selector = "bestaudio"
    elif option_id == "a-mp3":
        selector = "bestaudio/best/bv*"
        postprocessors.append(
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        )
    else:
        raise InputError("invalid_option", "未知的下载选项")

    return {"format": selector, "postprocessors": postprocessors, "extra": extra}

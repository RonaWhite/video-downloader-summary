"""封面图代理与本地缓存。

前端只请求 `/api/analyses/{id}/thumbnail`，本模块在服务端拉取源站封面并缓存到
`media_dir/thumbnails/`，因此：

* 浏览器侧不发跨站请求，CSP 的 `img-src 'self'` 不需要放宽；
* 有 Referer 防盗链的平台由服务端补齐请求头，不会出现裂图；
* 缓存命中后零外网请求，首屏之后的重复访问几乎无成本。

安全约束：只允许解析结果里记录的源地址，且必须落在已知平台的图片 CDN 后缀内，
禁止 IP 字面量、禁止跳转到非白名单主机、限制响应体积与类型。
"""
from __future__ import annotations

import hashlib
import ipaddress
from pathlib import Path
from time import monotonic
from typing import Any
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import httpx

# 各平台图片 CDN 后缀白名单。抖音/快手的图片域名带签名参数且子域常变，
# 因此按后缀匹配，而不是写死完整主机名。
ALLOWED_SUFFIXES: tuple[str, ...] = (
    "hdslb.com",          # 哔哩哔哩
    "bilivideo.com",
    "douyinpic.com",      # 抖音
    "douyinstatic.com",
    "douyincdn.com",
    "xhscdn.com",         # 小红书
    "xhsimg.com",
    "kuaishou.com",       # 快手
    "kwimgs.com",
    "gifshow.com",
    "yxrbv.com",
)

MAX_BYTES = 2 * 1024 * 1024
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp", "image/gif"}
TIMEOUT = httpx.Timeout(4.0, connect=3.0)
# Shared by variants and redirects; a slow CDN must not keep a browser request pending forever.
FETCH_BUDGET = 10.0


class ThumbnailError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _host_allowed(host: str) -> bool:
    host = host.lower().rstrip(".")
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return False  # 拒绝任何 IP 字面量
    except ValueError:
        pass
    return any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_SUFFIXES)


def validate(url: str) -> str:
    """校验封面地址，返回可安全请求的 URL。"""
    if not isinstance(url, str) or not url:
        raise ThumbnailError("no_thumbnail", "该视频没有可用封面")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ThumbnailError("no_thumbnail", "封面地址无效") from exc
    if parts.scheme not in ("http", "https"):
        raise ThumbnailError("no_thumbnail", "封面地址无效")
    if parts.username or parts.password or port not in (None, 80, 443):
        raise ThumbnailError("no_thumbnail", "封面地址无效")
    if not _host_allowed(parts.hostname or ""):
        raise ThumbnailError("no_thumbnail", "封面地址不在允许的来源内")
    return url


def cache_path(media_dir: Path, analysis_id: str, url: str) -> Path:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    safe_id = "".join(ch for ch in analysis_id if ch.isalnum() or ch in "-_")[:40]
    return media_dir / "thumbnails" / f"{safe_id}-{digest}.bin"


def _referer_for(url: str) -> str | None:
    host = (urlsplit(url).hostname or "").lower()
    if host.endswith("hdslb.com") or host.endswith("bilivideo.com"):
        return "https://www.bilibili.com/"
    if host.endswith("douyinpic.com") or host.endswith("douyinstatic.com"):
        return "https://www.douyin.com/"
    if host.endswith("xhscdn.com") or host.endswith("xhsimg.com"):
        return "https://www.xiaohongshu.com/"
    if host.endswith("kuaishou.com") or host.endswith("kwimgs.com"):
        return "https://www.kuaishou.com/"
    return None


def _candidates(url: str) -> list[str]:
    """优先请求平台自带的缩略图变体，失败再回退原图。

    哔哩哔哩图片服务支持 `@<宽>w_<高>h_<裁切>.webp` 后缀，能把 600KB 的封面压到
    20KB 以内，首屏明显更快；其他平台直接取原图。
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if (host.endswith("hdslb.com") or host.endswith("bilivideo.com")) and "@" not in parts.path:
        resized = parts._replace(path=parts.path + "@480w_270h_1c.webp").geturl()
        return [resized, url]
    return [url]


def _ua() -> str:
    return (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        " (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    )


def fetch(url: str, target: Path, proxy: str | None = None) -> tuple[Path, str]:
    """拉取封面并落盘，返回 (路径, content-type)。已缓存则直接命中。"""
    if target.exists() and target.stat().st_size > 0:
        return target, guess_mime(target)

    safe_url = validate(url)
    target.parent.mkdir(parents=True, exist_ok=True)
    headers: dict[str, str] = {"User-Agent": _ua(), "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}
    referer = _referer_for(safe_url)
    if referer:
        headers["Referer"] = referer

    client_kwargs: dict[str, Any] = {
        "timeout": TIMEOUT, "follow_redirects": False, "trust_env": False,
    }
    if proxy:
        client_kwargs["proxy"] = proxy

    last_error: ThumbnailError | None = None
    payload: tuple[bytes, str] | None = None
    deadline = monotonic() + FETCH_BUDGET
    with httpx.Client(**client_kwargs) as client:
        for candidate in _candidates(safe_url):
            try:
                payload = _download(client, candidate, headers, deadline)
                break
            except ThumbnailError as exc:
                last_error = exc
                continue
    if payload is None:
        raise last_error or ThumbnailError("no_thumbnail", "封面拉取失败")

    buffer, content_type = payload
    # Concurrent cards/tabs may request the same cover. Each writer needs its own temp file.
    tmp = target.with_name(f"{target.name}.{uuid4().hex}.part")
    try:
        tmp.write_bytes(buffer)
        try:
            tmp.replace(target)
        except PermissionError:
            # Windows may hold a concurrent cache reader open without delete sharing.
            # A completed winner is already usable; never turn that race into HTTP 500.
            if not target.exists() or target.stat().st_size == 0:
                raise
    finally:
        tmp.unlink(missing_ok=True)
    return target, (content_type or guess_mime(target))


def _download(
    client: httpx.Client, url: str, headers: dict[str, str], deadline: float,
) -> tuple[bytes, str]:
    try:
        for hop in range(4):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise ThumbnailError("no_thumbnail", "封面加载超时，请重试")
            # Validate BEFORE making each request, not after following an unsafe redirect.
            validate(url)
            timeout = httpx.Timeout(min(4.0, remaining), connect=min(3.0, remaining))
            with client.stream("GET", url, headers=headers, timeout=timeout) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location or hop == 3:
                        raise ThumbnailError("no_thumbnail", "封面重定向失败")
                    url = validate(urljoin(url, location))
                    continue
                if response.status_code != 200:
                    raise ThumbnailError("no_thumbnail", "封面拉取失败")
                content_type = (response.headers.get("content-type") or "").split(";")[0].strip().lower()
                if content_type and content_type not in ALLOWED_MIME:
                    raise ThumbnailError("no_thumbnail", "封面格式不支持")
                buffer = bytearray()
                for chunk in response.iter_bytes():
                    if monotonic() >= deadline:
                        raise ThumbnailError("no_thumbnail", "封面加载超时，请重试")
                    buffer.extend(chunk)
                    if len(buffer) > MAX_BYTES:
                        raise ThumbnailError("no_thumbnail", "封面体积过大")
                if not buffer:
                    raise ThumbnailError("no_thumbnail", "封面为空")
                return bytes(buffer), content_type
    except ThumbnailError:
        raise
    except httpx.HTTPError as exc:
        raise ThumbnailError("no_thumbnail", "封面拉取失败") from exc
    raise ThumbnailError("no_thumbnail", "封面拉取失败")


def guess_mime(path: Path) -> str:
    head = b""
    try:
        with path.open("rb") as handle:
            head = handle.read(12)
    except OSError:
        return "image/jpeg"
    if head.startswith(b"\x89PNG"):
        return "image/png"
    if head.startswith(b"GIF8"):
        return "image/gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"

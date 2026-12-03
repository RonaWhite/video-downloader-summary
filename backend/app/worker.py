"""独立解析/下载进程。

由调度器以 `python -m app.worker <request.json>` 启动，进程内只创建一个 YoutubeDL 实例。
通过事件文件（JSON Lines）向父进程报告，便于父进程无需解析 yt-dlp 的标准输出。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from yt_dlp import YoutubeDL
from yt_dlp.postprocessor import PostProcessor
from yt_dlp.utils import DownloadCancelled

from .engine import InputError, build_analysis, format_for_option, normalize_url

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 ClipSave/1.0"
)


class EventWriter:
    def __init__(self, path: Path):
        self._fp = open(path, "a", encoding="utf-8", buffering=1)
        self._last_progress = 0.0

    def write(self, payload: dict[str, Any]) -> None:
        self._fp.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._fp.flush()

    def progress(self, payload: dict[str, Any]) -> None:
        now = time.monotonic()
        if now - self._last_progress < 0.3:
            return
        self._last_progress = now
        self.write({"t": "progress", **payload})

    def close(self) -> None:
        try:
            self._fp.close()
        except OSError:
            pass


class _Logger:
    def __init__(self, log_path: Path):
        self._fp = open(log_path, "a", encoding="utf-8", buffering=1)

    def debug(self, msg: str) -> None:
        if msg.startswith("[debug] "):
            return
        self._write("debug", msg)

    def info(self, msg: str) -> None:
        self._write("info", msg)

    def warning(self, msg: str) -> None:
        self._write("warn", msg)

    def error(self, msg: str) -> None:
        self._write("error", msg)

    def _write(self, level: str, msg: str) -> None:
        try:
            self._fp.write(f"{level} {_ANSI_RE.sub('', str(msg))}\n")
            self._fp.flush()
        except OSError:
            pass


def _classify(message: str) -> tuple[str, bool]:
    text = message.lower()
    if "fresh cookies" in text or "cookie" in text or "login" in text or "sign in" in text:
        return "login_required", True
    if "403" in text or "forbidden" in text:
        return "forbidden", True
    if "429" in text or "too many requests" in text:
        return "rate_limited", True
    if "unsupported url" in text:
        return "unsupported_url", False
    if "no video formats" in text or "no formats" in text:
        return "no_formats", False
    if "timed out" in text or "timeout" in text:
        return "timeout", True
    if "ffmpeg" in text or "ffprobe" in text:
        return "ffmpeg_failed", False
    if "unable to download" in text or "connection" in text or "network" in text:
        return "network_error", True
    if "private" in text or "会员" in text or "权限" in text:
        return "access_denied", False
    return "download_failed", True


def _clean(message: str, limit: int = 500) -> str:
    text = _ANSI_RE.sub("", str(message)).replace("\r", " ").strip()
    text = re.sub(r"\s+", " ", text)
    return text[:limit]


_SHORT_LINK_HOSTS = ("b23.tv", "v.douyin.com", "xhslink.com", "xhslink.cn")


def _is_short_link_host(host: str) -> bool:
    return any(host == suffix or host.endswith("." + suffix) for suffix in _SHORT_LINK_HOSTS)


class _StopAtTargetRedirect(urllib.request.HTTPRedirectHandler):
    """只跟随短链服务自身的跳转，遇到目标站点即停止。

    小红书短链跳转到笔记页后，若继续请求该页面，桌面 UA 会被 302 到登录页；
    因此这里只取第一跳的规范地址，交给 yt-dlp 处理。
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _is_short_link_host((urlsplit(newurl).hostname or "").lower()):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        return None


def _resolve_short_link(url: str, proxy: str | None) -> str:
    """跟随分享短链跳转，返回最终地址。只有短链域名才会调用。"""
    handler = urllib.request.ProxyHandler(
        {"http": proxy, "https": proxy} if proxy else {}
    )
    opener = urllib.request.build_opener(handler, _StopAtTargetRedirect())
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": _UA})
    try:
        with opener.open(request, timeout=12) as response:
            final = response.geturl()
    except urllib.error.HTTPError as exc:
        location = exc.headers.get("Location") if exc.headers else None
        final = urljoin(url, location) if location else exc.geturl() or url
    except (urllib.error.URLError, TimeoutError, OSError):
        return url
    return final or url


def _prepare_url(raw: str, proxy: str | None) -> str:
    """归一化链接并跟随分享短链，解析与下载共用同一套入口。"""
    normalized = normalize_url(raw).url
    host = (urlsplit(normalized).hostname or "").lower()
    if not _is_short_link_host(host):
        return normalized
    resolved = _resolve_short_link(normalized, proxy)
    try:
        return normalize_url(resolved).url
    except InputError:
        raise InputError(
            "unsupported_platform", "分享短链跳转后的地址不属于受支持的视频页面"
        ) from None


def _ffprobe_path(ffmpeg_location: str | None) -> str | None:
    from shutil import which

    found = which("ffprobe")
    if found:
        return found
    if ffmpeg_location:
        for name in ("ffprobe.exe", "ffprobe"):
            candidate = Path(ffmpeg_location) / name
            if candidate.exists():
                return str(candidate)
    return None


def _probe(path: Path, ffmpeg_location: str | None) -> dict[str, Any]:
    ffprobe = _ffprobe_path(ffmpeg_location)
    if not ffprobe:
        raise RuntimeError("未找到 ffprobe，无法校验成品媒体")
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe 校验失败: {_clean(proc.stderr or '未知错误', 300)}")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    has_video = any(
        s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")
        for s in streams
    )
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    fmt = data.get("format") or {}
    duration = None
    try:
        duration = float(fmt.get("duration"))
    except (TypeError, ValueError):
        duration = None
    return {
        "has_video": has_video,
        "video_pixel_format": next((s.get("pix_fmt") for s in streams if s.get("codec_type") == "video"), None),
        "has_audio": has_audio,
        "duration": duration,
        "format_name": fmt.get("format_name"),
        "codecs": [s.get("codec_name") for s in streams if s.get("codec_name")],
        "size": int(fmt.get("size")) if str(fmt.get("size", "")).isdigit() else None,
    }


class _CapturePath(PostProcessor):
    """after_move 之后登记候选成品路径；路径仍需父进程与 worker 双重校验。"""

    def __init__(self, downloader: YoutubeDL, sink: list[str]):
        super().__init__(downloader)
        self._sink = sink

    def run(self, information: dict[str, Any]):  # noqa: ANN201 - 上游签名
        path = information.get("filepath")
        if path:
            self._sink.append(str(path))
        return [], information


def _analyze(req: dict[str, Any], events: EventWriter, log: _Logger) -> int:
    url = req["url"]
    try:
        resolved = _prepare_url(url, req.get("proxy"))
    except InputError as exc:
        events.write(
            {"t": "error", "code": exc.code, "message": exc.message, "retryable": False}
        )
        return 2

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": log,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "retries": 2,
        "extractor_retries": 1,
        "fragment_retries": 1,
        "cachedir": False,
        "proxy": req.get("proxy") or None,
        "ffmpeg_location": req.get("ffmpeg_location") or None,
    }
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(resolved, download=False)
        data = build_analysis(info or {})
        data["resolved_url"] = resolved
        events.write({"t": "result", **data})
        return 0
    except DownloadCancelled:
        events.write({"t": "cancelled"})
        return 3
    except InputError as exc:
        events.write({"t": "error", "code": exc.code, "message": exc.message, "retryable": True})
        return 2
    except Exception as exc:  # yt-dlp 会抛出多种 DownloadError
        code, retryable = _classify(str(exc))
        events.write(
            {"t": "error", "code": code, "message": _clean(exc), "retryable": retryable}
        )
        return 2


def _download(req: dict[str, Any], events: EventWriter, log: _Logger) -> int:
    work_dir = Path(req["work_dir"])
    work_dir.mkdir(parents=True, exist_ok=True)
    cancel_file = Path(req["cancel_file"])
    option = req["option"]
    max_bytes = int(req["max_bytes"])

    try:
        target_url = _prepare_url(req["url"], req.get("proxy"))
        plan = format_for_option(option)
    except InputError as exc:
        events.write({"t": "error", "code": exc.code, "message": exc.message, "retryable": False})
        return 2

    def cancelled() -> bool:
        return cancel_file.exists()

    captured: list[str] = []

    def on_progress(data: dict[str, Any]) -> None:
        if cancelled():
            raise DownloadCancelled("用户取消")
        if data.get("status") != "downloading":
            return
        events.progress(
            {
                "status": "downloading",
                "downloaded_bytes": data.get("downloaded_bytes"),
                "total_bytes": data.get("total_bytes") or data.get("total_bytes_estimate"),
                "speed": data.get("speed"),
                "eta": data.get("eta"),
                "fragment_index": data.get("fragment_index"),
                "fragment_count": data.get("fragment_count"),
            }
        )

    def on_postprocessor(data: dict[str, Any]) -> None:
        if cancelled():
            raise DownloadCancelled("用户取消")
        name = data.get("postprocessor", "")
        if name in ("MoveFiles", "MoveFilesAfterDownload") or "MoveFiles" in name:
            return
        events.write({"t": "stage", "phase": "postprocessing", "processor": name, "status": data.get("status")})

    ydl_opts: dict[str, Any] = {
        "format": plan["format"],
        "paths": {"home": str(work_dir), "temp": str(work_dir)},
        "outtmpl": {"default": "%(title).80B [%(id)s].%(ext)s"},
        "windowsfilenames": True,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": log,
        "progress_hooks": [on_progress],
        "postprocessor_hooks": [on_postprocessor],
        "socket_timeout": 20,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 1,
        "concurrent_fragment_downloads": 1,
        "max_filesize": max_bytes,
        "overwrites": False,
        "continuedl": True,
        "cachedir": False,
        "proxy": req.get("proxy") or None,
        "ffmpeg_location": req.get("ffmpeg_location") or None,
        "postprocessors": plan["postprocessors"],
        "ignoreerrors": False,
        "nocheckcertificate": False,
    }
    if plan["extra"].get("merge_output_format"):
        ydl_opts["merge_output_format"] = plan["extra"]["merge_output_format"]

    try:
        with YoutubeDL(ydl_opts) as ydl:
            ydl.add_post_processor(_CapturePath(ydl, captured), when="after_move")
            info = ydl.extract_info(target_url, download=True)
        if cancelled():
            events.write({"t": "cancelled"})
            return 3
        if not isinstance(info, dict):
            raise RuntimeError("引擎未返回下载结果")

        candidates: list[str] = list(captured)
        for item in info.get("requested_downloads") or []:
            path = item.get("filepath")
            if path:
                candidates.append(str(path))
        if info.get("filepath"):
            candidates.append(str(info["filepath"]))
        if info.get("_filename"):
            candidates.append(str(info["_filename"]))

        root = work_dir.resolve()
        target: Path | None = None
        for candidate in reversed(candidates):
            path = Path(candidate)
            if not path.is_absolute():
                path = root / path
            try:
                resolved = path.resolve()
                resolved.relative_to(root)
            except (ValueError, OSError):
                continue
            if resolved.is_file():
                target = resolved
                break
        if target is None:
            raise RuntimeError("下载已结束，但未找到可用的成品文件")
        size = target.stat().st_size
        if size <= 0:
            raise RuntimeError("成品文件为空")
        if size > max_bytes:
            target.unlink(missing_ok=True)
            raise RuntimeError("成品超过单任务大小上限")

        events.write({"t": "stage", "phase": "postprocessing", "processor": "verify", "status": "started"})
        probe = _probe(target, req.get("ffmpeg_location"))
        if option.get("kind") == "video" and not probe["has_video"]:
            raise RuntimeError("成品校验失败：文件不含视频轨")
        if option.get("kind") == "audio" and not probe["has_audio"]:
            raise RuntimeError("成品校验失败：文件不含音频轨")
        if option.get("kind") == "audio" and probe["has_video"]:
            raise RuntimeError("成品校验失败：音频文件含视频轨")

        from .subtitles import ASR_SOURCE, probe_subtitles
        probe["source_video_id"] = str(info.get("id") or "")
        events.write({"t": "stage", "phase": "postprocessing", "processor": "subtitles", "status": "started"})
        try:
            subtitles = probe_subtitles(target_url, probe.get("duration") or 0, work_dir, req.get("proxy"), info.get("id"))
        except Exception:
            subtitles = {**ASR_SOURCE, "fallback_reason": "平台字幕获取失败，将使用语音识别。"}
        if cancelled():
            events.write({"t": "cancelled"})
            return 3
        events.write(
            {
                "t": "result",
                "path": str(target),
                "filename": target.name,
                "size": size,
                "duration": probe.get("duration"),
                "probe": probe,
                "subtitles": subtitles,
            }
        )
        return 0
    except DownloadCancelled:
        events.write({"t": "cancelled"})
        return 3
    except Exception as exc:
        if cancelled():
            events.write({"t": "cancelled"})
            return 3
        code, retryable = _classify(str(exc))
        events.write({"t": "error", "code": code, "message": _clean(exc), "retryable": retryable})
        return 2


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: python -m app.worker <request.json>", file=sys.stderr)
        return 64
    request_path = Path(argv[1])
    req = json.loads(request_path.read_text(encoding="utf-8"))
    events = EventWriter(Path(req["event_file"]))
    log = _Logger(Path(req["log_file"]))
    try:
        if req["mode"] == "analyze":
            return _analyze(req, events, log)
        if req["mode"] == "download":
            return _download(req, events, log)
        events.write({"t": "error", "code": "bad_request", "message": "未知的 worker 模式", "retryable": False})
        return 64
    except Exception as exc:  # 兜底，避免结构化事件缺失
        events.write(
            {
                "t": "error",
                "code": "worker_crashed",
                "message": _clean(exc),
                "retryable": True,
            }
        )
        return 70
    finally:
        events.close()


if __name__ == "__main__":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    sys.exit(main(sys.argv))

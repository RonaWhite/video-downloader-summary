"""Timed platform subtitles, using yt-dlp and pysubs2; no ASR or guessed times."""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import pysubs2

from .processes import ProcessTree, popen_kwargs

MAX_BYTES = 8 * 1024 * 1024
ASR_SOURCE = {"kind": "asr", "label": "云端转写 · WhisperX 音频对齐"}


def parse_cues(data: str, ext: str, duration: float) -> list[dict]:
    if len(data.encode("utf-8")) > MAX_BYTES or not math.isfinite(duration) or duration <= 0:
        raise ValueError("subtitle size/duration")
    if ext == "json":
        raw = json.loads(data)["body"]
        cues = [(c["from"], c["to"], c["content"]) for c in raw]
    else:
        subs = pysubs2.SSAFile.from_string(data, format_=ext)
        cues = [(s.start / 1000, s.end / 1000, s.plaintext) for s in subs if not s.is_comment]
    if not cues or len(cues) > 50000:
        raise ValueError("subtitle cue count")
    segments, previous = [], -1.0
    for start, end, text in cues:
        start, end = float(start), float(end)
        if not all(map(math.isfinite, (start, end))) or not 0 <= start < end <= duration + 2 or start < previous:
            raise ValueError("subtitle timestamps")
        previous = start
        # Remove known subtitle markup; retain code/math such as vector<T> or a < b > c.
        text = html.unescape(re.sub(r"</?(?:b|i|u|s|font|c|v|lang|ruby|rt)(?:[ .][^>]*)?>", "", str(text), flags=re.I)).strip()
        if not text:
            continue
        if len(text) > 12000:
            raise ValueError("subtitle cue too long")
        segments.append({"id": f"sub-{len(segments)}", "text": text, "start_seconds": start,
                         "end_seconds": end, "alignment": "aligned", "coverage": 1,
                         "timing_source": "platform_subtitle"})
    # Reject isolated previews/trailers. Gaps in genuine speech remain untouched.
    if not segments or segments[-1]["end_seconds"] < duration * .8 or (duration > 30 and segments[0]["start_seconds"] > duration * .2):
        raise ValueError("subtitle appears incomplete")
    return segments


def digest(source: dict) -> str:
    return hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()


def public_source(source: dict) -> dict:
    return {k: v for k, v in source.items() if k not in {"segments", "source_url"}}


def select_subtitles(ydl, info: dict, duration: float) -> dict:
    original = str(info.get("language") or "").lower().split("-")[0]
    candidates = []
    for field in ("subtitles", "automatic_captions"):
        for language, tracks in (info.get(field) or {}).items():
            lang = language.lower()
            if lang in {"danmaku", "live_chat"}:
                continue
            base = lang.removeprefix("ai-").split("-")[0]
            if original and base != original:
                continue
            if not original and base not in {"zh", "en"}:
                continue
            automatic = field == "automatic_captions" or lang.startswith("ai-")
            # Bilibili exposes unknown-origin tracks under `subtitles` too.
            known_manual = field == "subtitles" and str(info.get("extractor_key", "")).lower() in {"youtube"}
            kind = "automatic" if automatic else "manual" if known_manual else "unknown"
            for track in tracks:
                if track.get("ext") not in {"srt", "vtt", "json", "ass", "ssa"} or "tlang=" in track.get("url", ""):
                    continue
                score = (0 if base == (original or "zh") else 1, {"manual": 0, "unknown": 1, "automatic": 2}[kind],
                         0 if track.get("ext") == "srt" else 1)
                candidates.append((score, language, kind, track))
    for _, language, kind, track in sorted(candidates, key=lambda x: x[0])[:6]:
        try:
            data = track.get("data")
            if data is None:
                headers = {**(info.get("http_headers") or {}), **(track.get("http_headers") or {})}
                from yt_dlp.networking import Request
                with ydl.urlopen(Request(track["url"], headers=headers)) as response:
                    body = response.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    continue
                data = body.decode("utf-8-sig")
            segments = parse_cues(data, track["ext"], duration)
            label = "平台自动字幕" if kind == "automatic" else "平台人工字幕" if kind == "manual" else "平台字幕（类型未标注）"
            return {"kind": "subtitle", "label": label, "language": language, "subtitle_type": kind,
                    "timing_source": "platform_subtitle", "video_id": str(info.get("id") or ""), "segments": segments}
        except Exception:
            continue
    return {**ASR_SOURCE, "fallback_reason": "未找到可用且覆盖完整的原语言字幕；可能需要登录或字幕校验未通过。"}


def probe_subtitles(url: str, duration: float, work: Path, proxy: str | None = None, expected_id: str | None = None) -> dict:
    """Bound all extractor/network work; never pass application secrets to yt-dlp."""
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="subtitle-", dir=work) as folder:
        root = Path(folder)
        request = root / "request.json"
        request.write_text(json.dumps({"url": url, "duration": duration, "proxy": proxy, "expected_id": expected_id, "output": str(root / "result.json")}), encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in {"DEEPSEEK_API_KEY", "CLIPSAVE_SECRET_FILE"}}
        env.update(TEMP=str(root), TMP=str(root), PYTHONDONTWRITEBYTECODE="1")
        tree, proc = ProcessTree(), None
        try:
            proc = subprocess.Popen([sys.executable, "-B", "-m", "app.subtitle_worker", str(request)],
                                    cwd=Path(__file__).resolve().parent.parent, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **popen_kwargs())
            tree.attach(proc)
            proc.wait(timeout=30)
            if proc.returncode == 0:
                result = json.loads((root / "result.json").read_text(encoding="utf-8"))
                return result
        except Exception:
            pass
        finally:
            if proc is not None and proc.poll() is None:
                tree.terminate()
                proc.wait(timeout=10)
            tree.close()
    return {**ASR_SOURCE, "fallback_reason": "平台字幕获取失败或超时，将使用语音识别。"}

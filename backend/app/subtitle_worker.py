"""Isolated, metadata-only subtitle acquisition using the existing extractor."""
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlsplit

from yt_dlp import YoutubeDL

from .subtitles import select_subtitles
from .worker import _prepare_url


def main():
    req = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    url = _prepare_url(req["url"], req.get("proxy"))
    with YoutubeDL({"skip_download": True, "noplaylist": True, "cachedir": False,
                    "writesubtitles": True, "writeautomaticsub": True, "quiet": True,
                    "socket_timeout": 8, "retries": 0, "extractor_retries": 0,
                    "proxy": req.get("proxy") or None}) as ydl:
        info = ydl.extract_info(url, download=False)
        if not isinstance(info, dict) or info.get("_type") in {"playlist", "multi_video"}:
            raise ValueError("expected one video")
        if req.get("expected_id") and str(info.get("id")) != str(req["expected_id"]):
            raise ValueError("subtitle video/part identity mismatch")
        # Historical downloads may predate source_video_id. Still enforce Bilibili's requested part.
        parts = urlsplit(url)
        part = (parse_qs(parts.query).get("p") or ["1"])[0]
        if parts.hostname and parts.hostname.endswith("bilibili.com") and part.isdigit() and int(part) > 1:
            if not str(info.get("id") or "").endswith(f"_p{int(part)}"):
                raise ValueError("subtitle video/part identity mismatch")
        if info.get("duration") and abs(float(info["duration"]) - req["duration"]) > max(3, req["duration"] * .02):
            raise ValueError("subtitle media duration mismatch")
        result = select_subtitles(ydl, info, req["duration"])
    Path(req["output"]).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()

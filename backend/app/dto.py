"""对外 DTO 组装：只暴露白名单字段，不返回 info_dict 或本机路径。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

RETRYABLE_CODES = {
    "login_required",
    "forbidden",
    "rate_limited",
    "timeout",
    "network_error",
    "interrupted",
    "download_failed",
    "worker_crashed",
    "busy",
}


def iso(ts: float | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(timespec="seconds")


def _public_option(option: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": option.get("id"),
        "kind": option.get("kind"),
        "label": option.get("label"),
        "height": option.get("height"),
        "ext": option.get("ext"),
        "approx_size": option.get("approx_size"),
        "note": option.get("note"),
    }


def _public_meta(row: dict[str, Any]) -> dict[str, Any]:
    """解析出的展示信息：只放行白名单字段，封面走服务端代理地址。"""
    raw: dict[str, Any] = {}
    if row.get("meta_json"):
        try:
            loaded = json.loads(row["meta_json"])
            if isinstance(loaded, dict):
                raw = loaded
        except (TypeError, ValueError):
            raw = {}
    tags = raw.get("tags")
    if not isinstance(tags, list):
        tags = []
    thumbnail = raw.get("thumbnail")
    has_thumb = isinstance(thumbnail, str) and thumbnail.startswith(("http://", "https://"))
    return {
        "thumbnail_url": f"/api/analyses/{row['id']}/thumbnail" if has_thumb else None,
        "description": raw.get("description") if isinstance(raw.get("description"), str) else None,
        "view_count": raw.get("view_count"),
        "like_count": raw.get("like_count"),
        "comment_count": raw.get("comment_count"),
        "upload_date": raw.get("upload_date") if isinstance(raw.get("upload_date"), str) else None,
        "tags": [str(tag) for tag in tags][:10],
        "channel": raw.get("channel") if isinstance(raw.get("channel"), str) else None,
        "webpage_url": raw.get("webpage_url") if isinstance(raw.get("webpage_url"), str) else None,
    }


def analysis_dto(row: dict[str, Any]) -> dict[str, Any]:
    options = []
    if row.get("options_json"):
        try:
            options = [_public_option(item) for item in json.loads(row["options_json"])]
        except (TypeError, ValueError):
            options = []
    error = None
    if row.get("error_code"):
        error = {
            "code": row["error_code"],
            "message": row.get("error_message") or "解析失败",
            "retryable": row["error_code"] in RETRYABLE_CODES,
        }
    return {
        "id": row["id"],
        "url": row["url"],
        "platform": row["platform"],
        "status": row["status"],
        "title": row.get("title"),
        "uploader": row.get("uploader"),
        "duration_seconds": row.get("duration"),
        "extractor": row.get("extractor"),
        "options": options,
        "meta": _public_meta(row),
        "error": error,
        "created_at": iso(row.get("created_at")),
        "updated_at": iso(row.get("updated_at")),
    }


def job_dto(row: dict[str, Any], artifact: dict[str, Any] | None = None) -> dict[str, Any]:
    option = {}
    try:
        option = _public_option(json.loads(row.get("option_json") or "{}"))
    except (TypeError, ValueError):
        option = {}
    progress = None
    if row.get("progress_json"):
        try:
            progress = json.loads(row["progress_json"])
        except (TypeError, ValueError):
            progress = None
    error = None
    if row.get("error_code"):
        error = {
            "code": row["error_code"],
            "message": row.get("error_message") or "任务失败",
            "retryable": row["error_code"] in RETRYABLE_CODES,
        }
    return {
        "id": row["id"],
        "analysis_id": row["analysis_id"],
        "platform": row["platform"],
        "title": row.get("title"),
        "status": row["status"],
        "option": option,
        "progress": progress,
        "artifact": artifact_dto(artifact) if artifact else None,
        "error": error,
        "created_at": iso(row.get("created_at")),
        "started_at": iso(row.get("started_at")),
        "finished_at": iso(row.get("finished_at")),
        "updated_at": iso(row.get("updated_at")),
    }


def artifact_dto(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "retained": bool(row.get("retained")),
        "id": row["id"],
        "filename": row["filename"],
        "size": row.get("size"),
        "mime": row.get("mime"),
        "sha256": row.get("sha256"),
        "duration_seconds": row.get("duration"),
        "expires_at": iso(row.get("expires_at")),
        "download_url": f"/api/artifacts/{row['id']}/download",
    }

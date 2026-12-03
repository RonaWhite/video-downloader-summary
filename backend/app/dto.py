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

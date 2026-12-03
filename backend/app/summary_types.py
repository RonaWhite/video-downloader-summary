"""Validated learning notes and public DTOs. Model output never supplies time."""
from __future__ import annotations

import json
import math
import time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from .dto import iso


class Point(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=300)
    explanation: str = Field(min_length=1, max_length=6000)
    type: Literal["concept", "method", "conclusion"] = "concept"
    source_segment_ids: list[str] = Field(min_length=1, max_length=100)


class Chapter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=6000)
    source_segment_ids: list[str] = Field(min_length=1, max_length=200)


class Notes(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overview: str = Field(min_length=1, max_length=12000)
    chapters: list[Chapter] = Field(min_length=1, max_length=200)
    knowledge_points: list[Point] = Field(max_length=300)
    limitations: list[str] = Field(default_factory=list, max_length=50)
    schema_version: Literal[1] = 1


def validate_notes(data: dict, segments: list[dict]) -> dict:
    notes = Notes.model_validate(data).model_dump()
    sources = {s["id"]: s for s in segments}
    for item in notes["chapters"] + notes["knowledge_points"]:
        ids = item["source_segment_ids"]
        if any(s not in sources for s in ids):
            raise ValueError("引用了不存在的转录句子")
        for source_id in ids:
            source = sources[source_id]
            if source.get("alignment") == "aligned":
                start, end = source.get("start_seconds"), source.get("end_seconds")
                if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or not math.isfinite(start) or not math.isfinite(end) or not 0 <= start < end:
                    raise ValueError("原文定位无效")
        aligned = [sources[s] for s in ids if sources[s].get("alignment") == "aligned"]
        item["start_seconds"] = min((s["start_seconds"] for s in aligned), default=None)
        item["end_seconds"] = max((s["end_seconds"] for s in aligned), default=None)
    notes["chapters"].sort(key=lambda c: c["start_seconds"] if c["start_seconds"] is not None else math.inf)
    return notes


def summary_dto(row: dict, usage: dict | None = None) -> dict:
    from .subtitles import ASR_SOURCE, public_source
    return {
        "transcript_source": public_source(json.loads(row.get("transcript_source_json") or "null") or ASR_SOURCE),
        "id": row["id"], "artifact_id": row["artifact_id"], "title": row["title"],
        "source_url": row.get("source_url"), "duration_seconds": row["duration"], "model": row["model"],
        "status": row["status"], "progress": json.loads(row.get("progress_json") or "{}"),
        "result": json.loads(row["result_json"]) if row.get("result_json") else None,
        "error": {"code": row["error_code"], "message": row["error_message"], "retryable": row["error_code"] not in {"no_audio", "duration_exceeded"}} if row.get("error_code") else None,
        "created_at": iso(row["created_at"]), "updated_at": iso(row["updated_at"]),
        "elapsed_seconds": max(0, int((row.get("finished_at") or time.time()) - row["created_at"])),
        "media_available": bool(row.get("media_expires_at") and row["media_expires_at"] > __import__("time").time()),
        "usage": usage or {},
    }

"""SQLite 持久化：解析结果、任务、产物。

每个线程使用独立连接；所有写操作使用短事务。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    url TEXT NOT NULL,
    platform TEXT NOT NULL,
    status TEXT NOT NULL,
    title TEXT,
    uploader TEXT,
    duration REAL,
    extractor TEXT,
    options_json TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    analysis_id TEXT NOT NULL,
    option_id TEXT NOT NULL,
    option_json TEXT NOT NULL,
    url TEXT NOT NULL,
    platform TEXT NOT NULL,
    title TEXT,
    status TEXT NOT NULL,
    progress_json TEXT,
    error_code TEXT,
    error_message TEXT,
    artifact_id TEXT,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    path TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime TEXT,
    size INTEGER,
    sha256 TEXT,
    duration REAL,
    probe_json TEXT,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_analyses_created ON analyses(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_artifacts_expires ON artifacts(expires_at);
CREATE TABLE IF NOT EXISTS artifact_subtitles(
 artifact_id TEXT PRIMARY KEY, media_sha256 TEXT NOT NULL, source_url TEXT NOT NULL,
 duration REAL NOT NULL, payload_json TEXT NOT NULL, checked_at REAL NOT NULL);
"""


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Store:
    def __init__(self, db_path: Path):
        self._path = Path(db_path)
        self._local = threading.local()

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self._path, timeout=15, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return conn

    def init(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._conn()
        conn.executescript(SCHEMA)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(analyses)")}
        if "meta_json" not in columns:
            conn.execute("ALTER TABLE analyses ADD COLUMN meta_json TEXT")

    # ---------------- analyses ----------------
    def artifact_retained(self, artifact_id: str) -> bool:
        # Downloads also work without the optional summary schema.
        if not self._conn().execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='summaries'").fetchone():
            return False
        return bool(self._conn().execute(
            "SELECT 1 FROM summaries WHERE artifact_id=? AND media_retained=1 LIMIT 1", (artifact_id,)).fetchone())

    def retained_media(self) -> list[dict[str, Any]]:
        """笔记还保留着媒体关联的行，最久没动过的排在前面（用于超量时先释放）。"""
        if not self._conn().execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='summaries'").fetchone():
            return []
        rows = self._conn().execute(
            "SELECT s.id AS id, s.artifact_id AS artifact_id, s.updated_at AS updated_at, a.path AS path"
            " FROM summaries s JOIN artifacts a ON a.id = s.artifact_id"
            " WHERE s.media_retained=1 AND s.artifact_id IS NOT NULL"
            " ORDER BY s.updated_at ASC, s.id ASC").fetchall()
        return [dict(row) for row in rows]

    def create_analysis(self, session_id: str, url: str, platform: str) -> dict[str, Any]:
        now = time.time()
        analysis_id = new_id("an")
        self._conn().execute(
            "INSERT INTO analyses (id, session_id, url, platform, status, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'queued', ?, ?)",
            (analysis_id, session_id, url, platform, now, now),
        )
        return self.get_analysis(analysis_id, session_id)  # type: ignore[return-value]

    def mark_analysis_running(self, analysis_id: str) -> None:
        self._conn().execute(
            "UPDATE analyses SET status='extracting', updated_at=? WHERE id=? AND status='queued'",
            (time.time(), analysis_id),
        )

    def finish_analysis_success(self, analysis_id: str, data: dict[str, Any]) -> None:
        self._conn().execute(
            "UPDATE analyses SET status='succeeded', title=?, uploader=?, duration=?, extractor=?,"
            " options_json=?, meta_json=?, error_code=NULL, error_message=NULL, updated_at=? WHERE id=?",
            (
                data["title"],
                data.get("uploader"),
                data.get("duration"),
                data.get("extractor"),
                json.dumps(data["options"], ensure_ascii=False),
                json.dumps(data.get("meta") or {}, ensure_ascii=False),
                time.time(),
                analysis_id,
            ),
        )

    def finish_analysis_failure(self, analysis_id: str, code: str, message: str) -> None:
        self._conn().execute(
            "UPDATE analyses SET status='failed', error_code=?, error_message=?, updated_at=? WHERE id=?",
            (code, message[:800], time.time(), analysis_id),
        )

    def get_analysis(self, analysis_id: str, session_id: str | None = None) -> dict[str, Any] | None:
        sql = "SELECT * FROM analyses WHERE id=?"
        params: list[Any] = [analysis_id]
        if session_id is not None:
            sql += " AND session_id=?"
            params.append(session_id)
        row = self._conn().execute(sql, params).fetchone()
        return dict(row) if row else None

    def list_analyses(self, session_id: str, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM analyses WHERE session_id=? ORDER BY created_at DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def queued_analyses(self, limit: int) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM analyses WHERE status='queued' ORDER BY created_at ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def count_active_analyses(self) -> int:
        row = self._conn().execute(
            "SELECT COUNT(*) AS n FROM analyses WHERE status IN ('queued','extracting')"
        ).fetchone()
        return int(row["n"]) if row else 0

    def count_active_analyses_for(self, session_id: str) -> int:
        row = self._conn().execute(
            "SELECT COUNT(*) AS n FROM analyses WHERE session_id=? AND status IN ('queued','extracting')",
            (session_id,),
        ).fetchone()
        return int(row["n"]) if row else 0

    # ---------------- jobs ----------------
    def create_job(
        self, session_id: str, analysis: dict[str, Any], option: dict[str, Any]
    ) -> dict[str, Any]:
        now = time.time()
        job_id = new_id("job")
        self._conn().execute(
            "INSERT INTO jobs (id, session_id, analysis_id, option_id, option_json, url, platform,"
            " title, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)",
            (
                job_id,
                session_id,
                analysis["id"],
                option["id"],
                json.dumps(option, ensure_ascii=False),
                analysis["url"],
                analysis["platform"],
                analysis.get("title"),
                now,
                now,
            ),
        )
        return self.get_job(job_id, session_id)  # type: ignore[return-value]

    def set_job_status(self, job_id: str, status: str) -> None:
        self._conn().execute(
            "UPDATE jobs SET status=?, updated_at=? WHERE id=?",
            (status, time.time(), job_id),
        )

    def mark_job_started(self, job_id: str) -> None:
        now = time.time()
        self._conn().execute(
            "UPDATE jobs SET status='downloading', started_at=?, updated_at=?"
            " WHERE id=? AND status='queued'",
            (now, now, job_id),
        )

    def update_job_progress(self, job_id: str, progress: dict[str, Any]) -> None:
        self._conn().execute(
            "UPDATE jobs SET progress_json=?, updated_at=? WHERE id=?",
            (json.dumps(progress, ensure_ascii=False), time.time(), job_id),
        )

    def finish_job(
        self,
        job_id: str,
        status: str,
        *,
        artifact_id: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        now = time.time()
        self._conn().execute(
            "UPDATE jobs SET status=?, artifact_id=?, error_code=?, error_message=?,"
            " finished_at=?, updated_at=? WHERE id=?",
            (status, artifact_id, error_code, (error_message or "")[:800] or None, now, now, job_id),
        )

    def get_job(self, job_id: str, session_id: str | None = None) -> dict[str, Any] | None:
        sql = "SELECT * FROM jobs WHERE id=?"
        params: list[Any] = [job_id]
        if session_id is not None:
            sql += " AND session_id=?"
            params.append(session_id)
        row = self._conn().execute(sql, params).fetchone()
        return dict(row) if row else None

    def list_jobs(self, session_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM jobs WHERE session_id=? ORDER BY created_at DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def queued_jobs(self, limit: int) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def active_jobs(self) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM jobs WHERE status IN ('queued','downloading','postprocessing','cancelling')"
            " ORDER BY created_at ASC"
        ).fetchall()
        return [dict(row) for row in rows]

    def count_active_jobs(self) -> int:
        row = self._conn().execute(
            "SELECT COUNT(*) AS n FROM jobs WHERE status IN ('queued','downloading','postprocessing','cancelling')"
        ).fetchone()
        return int(row["n"]) if row else 0

    def count_active_jobs_for(self, session_id: str) -> int:
        row = self._conn().execute(
            "SELECT COUNT(*) AS n FROM jobs WHERE session_id=? AND status IN ('queued','downloading','postprocessing','cancelling')",
            (session_id,),
        ).fetchone()
        return int(row["n"]) if row else 0

    def move_back_to_queue(self, job_id: str) -> None:
        self._conn().execute(
            "UPDATE jobs SET status='queued', started_at=NULL, finished_at=NULL, progress_json=NULL,"
            " error_code=NULL, error_message=NULL, artifact_id=NULL, updated_at=? WHERE id=?",
            (time.time(), job_id),
        )

    def delete_job(self, job_id: str) -> None:
        self._conn().execute("DELETE FROM jobs WHERE id=?", (job_id,))

    def mark_interrupted(self) -> int:
        now = time.time()
        cur = self._conn().execute(
            "UPDATE jobs SET status='failed', error_code='interrupted',"
            " error_message='服务重启，任务已中断，可手动重试', finished_at=?, updated_at=?"
            " WHERE status IN ('queued','downloading','postprocessing','cancelling')",
            (now, now),
        )
        self._conn().execute(
            "UPDATE analyses SET status='failed', error_code='interrupted',"
            " error_message='服务重启，解析已中断', updated_at=? WHERE status IN ('queued','extracting')",
            (now,),
        )
        return cur.rowcount or 0

    # ---------------- artifacts ----------------
    def create_artifact(
        self,
        *,
        job_id: str,
        session_id: str,
        path: str,
        filename: str,
        mime: str,
        size: int,
        sha256: str,
        duration: float | None,
        probe: dict[str, Any],
        expires_at: float,
    ) -> dict[str, Any]:
        artifact_id = new_id("art")
        self._conn().execute(
            "INSERT INTO artifacts (id, job_id, session_id, path, filename, mime, size, sha256,"
            " duration, probe_json, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                artifact_id,
                job_id,
                session_id,
                path,
                filename,
                mime,
                size,
                sha256,
                duration,
                json.dumps(probe, ensure_ascii=False),
                time.time(),
                expires_at,
            ),
        )
        return self.get_artifact(artifact_id)  # type: ignore[return-value]

    def get_artifact(self, artifact_id: str, session_id: str | None = None) -> dict[str, Any] | None:
        sql = "SELECT * FROM artifacts WHERE id=?"
        params: list[Any] = [artifact_id]
        if session_id is not None:
            sql += " AND session_id=?"
            params.append(session_id)
        row = self._conn().execute(sql, params).fetchone()
        return {**dict(row), "retained": self.artifact_retained(artifact_id)} if row else None

    def expired_artifacts(self, now: float) -> list[dict[str, Any]]:
        rows = self._conn().execute(
            "SELECT * FROM artifacts WHERE expires_at <= ?", (now,)
        ).fetchall()
        return [dict(row) for row in rows]

    def delete_artifact(self, artifact_id: str) -> None:
        self._conn().execute("DELETE FROM artifact_subtitles WHERE artifact_id=?", (artifact_id,))
        self._conn().execute("DELETE FROM artifacts WHERE id=?", (artifact_id,))

    def save_subtitles(self, artifact: dict, url: str, duration: float, payload: dict) -> None:
        self._conn().execute("INSERT OR REPLACE INTO artifact_subtitles VALUES(?,?,?,?,?,?)",
            (artifact["id"], artifact["sha256"], url, duration, json.dumps(payload, ensure_ascii=False), time.time()))

    def cached_subtitles(self, artifact: dict, url: str, duration: float) -> dict | None:
        row = self._conn().execute("SELECT * FROM artifact_subtitles WHERE artifact_id=?", (artifact["id"],)).fetchone()
        if not row or row["media_sha256"] != artifact["sha256"] or row["source_url"] != url or abs(row["duration"] - duration) > 2:
            return None
        payload = json.loads(row["payload_json"])
        if payload.get("kind") != "subtitle" and time.time() - row["checked_at"] > 3600:
            return None
        return payload

    def clear_artifact_reference(self, artifact_id: str) -> None:
        self._conn().execute(
            "UPDATE jobs SET artifact_id=NULL WHERE artifact_id=?", (artifact_id,)
        )

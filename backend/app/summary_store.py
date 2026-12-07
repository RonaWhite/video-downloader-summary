"""Summary persistence, isolated from the existing download contract."""
from __future__ import annotations

import json
import time
from typing import Any

from . import quota
from .storage import Store, new_id

ACTIVE = ("queued", "preparing", "transcribing", "aligning", "summarizing", "validating", "cancelling")
WINDOW_SECONDS = 20
SCHEMA = """
CREATE TABLE IF NOT EXISTS summary_migrations(version INTEGER PRIMARY KEY, applied_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS summaries(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL, artifact_id TEXT NOT NULL,
 source_job_id TEXT, title TEXT NOT NULL, source_url TEXT, source_sha256 TEXT NOT NULL,
 fingerprint TEXT NOT NULL, duration REAL NOT NULL, model TEXT NOT NULL,
 status TEXT NOT NULL, progress_json TEXT, result_json TEXT, error_code TEXT, error_message TEXT,
 created_at REAL NOT NULL, updated_at REAL NOT NULL, finished_at REAL, media_expires_at REAL,
 UNIQUE(session_id, fingerprint));
CREATE TABLE IF NOT EXISTS summary_attempts(
 id TEXT PRIMARY KEY, summary_id TEXT NOT NULL, status TEXT NOT NULL, error_code TEXT,
 error_message TEXT, created_at REAL NOT NULL, finished_at REAL);
CREATE TABLE IF NOT EXISTS summary_windows(
 summary_id TEXT NOT NULL, idx INTEGER NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
 text TEXT, request_id TEXT, segments_json TEXT, PRIMARY KEY(summary_id,idx));
CREATE TABLE IF NOT EXISTS summary_chunks(
 summary_id TEXT NOT NULL, fingerprint TEXT NOT NULL, result_json TEXT NOT NULL,
 PRIMARY KEY(summary_id,fingerprint));
CREATE TABLE IF NOT EXISTS summary_requests(
 id TEXT PRIMARY KEY, summary_id TEXT NOT NULL, attempt_id TEXT NOT NULL, kind TEXT NOT NULL,
 status TEXT NOT NULL, reserved_cost REAL NOT NULL, audio_seconds REAL,
 input_tokens INTEGER, output_tokens INTEGER, request_id TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS summary_previews(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL, artifact_id TEXT NOT NULL,
 payload_json TEXT NOT NULL, expires_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_summaries_history ON summaries(session_id,created_at DESC,id DESC);
INSERT OR IGNORE INTO summary_migrations VALUES(1, strftime('%s','now'));
"""


class SummaryStore(Store):
    def init(self) -> None:
        super().init()
        self._conn().executescript(SCHEMA)
        quota.init(self._conn())
        columns = {r[1] for r in self._conn().execute("PRAGMA table_info(summaries)")}
        if "media_retained" not in columns:
            self._conn().execute("ALTER TABLE summaries ADD COLUMN media_retained INTEGER NOT NULL DEFAULT 1")
        if "transcript_source_json" not in columns:
            self._conn().execute("ALTER TABLE summaries ADD COLUMN transcript_source_json TEXT")

    def get(self, sid: str, session_id: str | None = None) -> dict[str, Any] | None:
        sql = "SELECT * FROM summaries WHERE id=?"
        args: list[Any] = [sid]
        if session_id is not None:
            sql += " AND session_id=?"
            args.append(session_id)
        row = self._conn().execute(sql, args).fetchone()
        return dict(row) if row else None

    def history(self, session: str, limit: int = 50, cursor: str | None = None) -> list[dict]:
        args: list[Any] = [session]
        sql = "SELECT * FROM summaries WHERE session_id=?"
        if cursor:
            anchor = self.get(cursor, session)
            if anchor:
                sql += " AND (created_at < ? OR (created_at=? AND id<?))"
                args += [anchor["created_at"], anchor["created_at"], anchor["id"]]
            else:
                return []
        sql += " ORDER BY created_at DESC,id DESC LIMIT ?"
        return [dict(x) for x in self._conn().execute(sql, [*args, limit])]

    def create(self, session: str, artifact: dict, payload: dict, fingerprint: str, model: str) -> tuple[dict, bool]:
        sid, now = new_id("sum"), time.time()
        self._conn().execute(
            "INSERT OR IGNORE INTO summaries(id,session_id,artifact_id,source_job_id,title,source_url,"
            "source_sha256,fingerprint,duration,model,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'queued',?,?)",
            (sid, session, artifact["id"], artifact["job_id"], payload["title"], payload.get("source_url"),
             artifact["sha256"], fingerprint, payload["duration"], model, now, now),
        )
        row = self._conn().execute("SELECT * FROM summaries WHERE session_id=? AND fingerprint=?", (session, fingerprint)).fetchone()
        result = dict(row)
        fresh = result["id"] == sid
        if fresh:
            self._conn().execute("UPDATE summaries SET transcript_source_json=? WHERE id=?",
                (json.dumps(payload.get("transcript_source") or {"kind": "asr"}, ensure_ascii=False), sid))
            result = self.get(sid)
            self.attempt(sid)
        return result, fresh

    def attempt(self, sid: str) -> str:
        aid = new_id("try")
        self._conn().execute("INSERT INTO summary_attempts(id,summary_id,status,created_at) VALUES(?,?,'queued',?)", (aid, sid, time.time()))
        return aid

    def attempt_id(self, sid: str) -> str:
        return self._conn().execute("SELECT id FROM summary_attempts WHERE summary_id=? ORDER BY created_at DESC LIMIT 1", (sid,)).fetchone()[0]

    def update(self, sid: str, status: str, progress: dict | None = None) -> bool:
        cur = self._conn().execute(
            "UPDATE summaries SET status=?,progress_json=?,updated_at=? WHERE id=? AND status IN "
            "('queued','preparing','transcribing','aligning','summarizing','validating')",
            (status, json.dumps(progress or {}, ensure_ascii=False), time.time(), sid),
        )
        return cur.rowcount > 0

    def finish(self, sid: str, status: str, *, result: dict | None = None, code: str | None = None, message: str | None = None) -> None:
        now = time.time()
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.get(sid)
            if not row or row["status"] not in ACTIVE:
                conn.execute("COMMIT")
                return
            if row["status"] == "cancelling":
                status, result, code, message = "cancelled", None, None, None
            conn.execute("UPDATE summaries SET status=?,result_json=?,error_code=?,error_message=?,finished_at=?,updated_at=? WHERE id=?",
                         (status, json.dumps(result, ensure_ascii=False) if result is not None else None, code, message, now, now, sid))
            conn.execute("UPDATE summary_attempts SET status=?,error_code=?,error_message=?,finished_at=? WHERE id=?",
                         (status, code, message, now, self.attempt_id(sid)))
            if status in ("failed", "cancelled"):
                # 免费额度只在真正生成成功时才算用掉；失败、取消、重启中断都退还。
                quota.refund(conn, sid, now)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    def recover(self) -> None:
        rows = self._conn().execute("SELECT id FROM summaries WHERE status NOT IN ('succeeded','failed','cancelled')").fetchall()
        for row in rows:
            # A cancellation request survives process restarts as cancelled.
            self.finish(row[0], "failed", code="interrupted", message="服务重启，任务已中断；重试将复用已完成步骤。")

    def windows(self, sid: str) -> list[dict]:
        return [dict(r) for r in self._conn().execute("SELECT * FROM summary_windows WHERE summary_id=? ORDER BY idx", (sid,))]

    def segments(self, sid: str) -> list[dict]:
        return [seg for window in self.windows(sid) for seg in json.loads(window["segments_json"] or "[]")]

    def usage(self, sid: str) -> dict:
        row = self._conn().execute("SELECT COUNT(*) requests,COALESCE(SUM(reserved_cost),0) reserved_yuan,"
            "COALESCE(SUM(audio_seconds),0) audio_seconds,COALESCE(SUM(input_tokens),0) input_tokens,"
            "COALESCE(SUM(output_tokens),0) output_tokens,COALESCE(SUM(status='unknown'),0) unknown_requests "
            "FROM summary_requests WHERE summary_id=?", (sid,)).fetchone()
        return dict(row)

    def spent_since(self, since: float) -> float:
        """本机（全站、跨身份、跨任务）在 since 之后预留的 DeepSeek 花费合计。"""
        row = self._conn().execute(
            "SELECT COALESCE(SUM(reserved_cost),0) FROM summary_requests WHERE created_at>=?", (since,)).fetchone()
        return float(row[0] or 0)

    def reserve(self, sid: str, aid: str, kind: str, cost: float, budget: float, seconds: float = 0,
                daily_budget: float = 0.0, day_start: float = 0.0) -> str | None:
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            spent = conn.execute("SELECT COALESCE(SUM(reserved_cost),0) FROM summary_requests WHERE summary_id=?", (sid,)).fetchone()[0]
            rid = new_id("req") if spent + cost <= budget else None
            if rid and daily_budget > 0:
                used = conn.execute(
                    "SELECT COALESCE(SUM(reserved_cost),0) FROM summary_requests WHERE created_at>=?",
                    (day_start,)).fetchone()[0]
                if float(used or 0) + cost > daily_budget:
                    rid = None
            if rid:
                conn.execute("INSERT INTO summary_requests(id,summary_id,attempt_id,kind,status,reserved_cost,audio_seconds,created_at) VALUES(?,?,?,?,'unknown',?,?,?)",
                             (rid, sid, aid, kind, cost, seconds, time.time()))
            conn.execute("COMMIT")
            return rid
        except BaseException:
            conn.execute("ROLLBACK")
            raise

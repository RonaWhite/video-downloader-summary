"""每日免费学习总结额度。

口径（用户确认）：免费用户每天总共 3 次生成学习总结，字幕路线与云端转写
路线都计次；视频下载不受影响。计数以本机本地日期为准，跨天自动重置。

扣次时机：提交时预占，失败或取消退还；重试会重新占用一次，不会重复扣。
删除笔记不退还——那次生成已经真实花掉了模型额度。
"""
from __future__ import annotations

import time
from datetime import datetime

from .storage import new_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS quota_usage(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, day TEXT NOT NULL,
 summary_id TEXT NOT NULL, status TEXT NOT NULL,
 created_at REAL NOT NULL, updated_at REAL NOT NULL,
 UNIQUE(owner, summary_id));
CREATE INDEX IF NOT EXISTS idx_quota_day ON quota_usage(owner, day, status);
"""


class QuotaError(Exception):
    """Raised when today's free generations are used up."""

    def __init__(self, message: str, limit: int = 0, used: int = 0):
        super().__init__(message)
        self.code = "quota_exhausted"
        self.message = message
        self.status = 402
        self.limit = limit
        self.used = used


def init(conn) -> None:
    conn.executescript(SCHEMA)


def today(now: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if now is None else now).strftime("%Y-%m-%d")


def day_start(now: float | None = None) -> float:
    """Local midnight as a unix timestamp; the全站预算 window resets here."""
    moment = datetime.fromtimestamp(time.time() if now is None else now)
    return moment.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _count(conn, owner: str, day: str) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM quota_usage WHERE owner=? AND day=? AND status='used'", (owner, day)
    ).fetchone()[0]


def snapshot(conn, owner: str, limit: int, now: float | None = None) -> dict:
    day = today(now)
    used = _count(conn, owner, day)
    if limit <= 0:
        return {"limited": False, "limit": 0, "used": used, "remaining": None, "date": day}
    return {"limited": True, "limit": limit, "used": used, "remaining": max(0, limit - used), "date": day}


def exhausted_message(limit: int) -> str:
    return f"今天的 {limit} 次免费学习总结已用完，明天会自动恢复；视频下载仍然免费、不限次数。"


def charge_in_tx(conn, owner: str, summary_id: str, limit: int, now: float | None = None) -> dict:
    """Occupy one generation for `summary_id` inside the caller's transaction.

    Idempotent for the same summary: an already-charged summary is not charged
    twice (this is what makes retry safe). A refunded summary may be charged
    again, on today's date, if today still has room.
    """
    stamp = time.time()
    day = today(now)
    row = conn.execute(
        "SELECT * FROM quota_usage WHERE owner=? AND summary_id=?", (owner, summary_id)
    ).fetchone()
    if row and row["status"] == "used":
        return snapshot(conn, owner, limit, now)
    used = _count(conn, owner, day)
    if limit > 0 and used >= limit:
        raise QuotaError(exhausted_message(limit), limit, used)
    if row:
        conn.execute(
            "UPDATE quota_usage SET day=?,status='used',updated_at=? WHERE id=?", (day, stamp, row["id"])
        )
    else:
        conn.execute(
            "INSERT INTO quota_usage VALUES(?,?,?,?,'used',?,?)",
            (new_id("qta"), owner, day, summary_id, stamp, stamp),
        )
    return snapshot(conn, owner, limit, now)


def charge(conn, owner: str, summary_id: str, limit: int, now: float | None = None) -> dict:
    conn.execute("BEGIN IMMEDIATE")
    try:
        state = charge_in_tx(conn, owner, summary_id, limit, now)
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except Exception:  # pragma: no cover - rollback after a failed rollback is not our problem
            pass
        raise
    return state


def refund(conn, summary_id: str, now: float | None = None) -> None:
    """Give the generation back after a failure or cancellation.

    Called inside an existing transaction (see `SummaryStore.finish`), so it never
    opens one of its own.
    """
    conn.execute(
        "UPDATE quota_usage SET status='refunded', updated_at=? WHERE summary_id=? AND status='used'",
        (time.time() if now is None else now, summary_id),
    )

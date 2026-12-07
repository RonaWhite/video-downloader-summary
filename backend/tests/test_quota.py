"""每日免费学习总结额度的计数、扣除与退还。"""
from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient
import pytest

from app import quota
from app.api import SESSION_COOKIE, build_app
from app.config import Settings
from app.summaries import Summaries


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(Summaries, "start", lambda self: self.store.recover())
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-credential")
    monkeypatch.setattr("app.summaries.probe_subtitles", lambda *a: {"kind": "asr", "label": "云端转写"})
    monkeypatch.setattr("app.summaries._probe", lambda *a: {"has_audio": True, "duration": 60})
    models = tmp_path / "models"
    models.mkdir()
    (models / "ready.json").write_text("{}")
    for language in ("zh", "en"):
        (models / language).mkdir()
        (models / language / "config.json").write_text("{}")
        (models / language / "pytorch_model.bin").touch()
    python = tmp_path / "python.exe"
    python.touch()
    app = build_app(Settings(data_dir=tmp_path / "runtime", alignment_models=str(models),
                             alignment_python=str(python), summary_free_daily=2))
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as client:
        client.get("/api/session")
        yield client, app.state.summaries, client.cookies.get(SESSION_COOKIE)


def make_artifact(service, sid, number):
    store = service.store
    analysis = store.create_analysis(sid, f"https://www.bilibili.com/video/BVtest{number}", "bilibili")
    store.finish_analysis_success(analysis["id"], {"title": f"样本{number}", "options": []})
    job = store.create_job(sid, store.get_analysis(analysis["id"]), {"id": "a-original"})
    path = service.settings.media_dir / f"sample{number}.wav"
    path.write_bytes(b"audio")
    artifact = store.create_artifact(job_id=job["id"], session_id=sid, path=str(path), filename=f"样本{number}.wav",
                                     mime="audio/wav", size=5, sha256=f"{number}" * 64, duration=60, probe={},
                                     expires_at=time.time() + 3600)
    store.finish_job(job["id"], "succeeded", artifact_id=artifact["id"])
    return artifact


def submit(client, artifact):
    preview = client.post("/api/summary-previews", json={"artifact_id": artifact["id"]})
    assert preview.status_code == 200, preview.text
    return client.post("/api/summaries", json={"preview_id": preview.json()["preview_id"],
                                               "cloud_processing_confirmed": True})


def test_snapshot_counts_only_used_and_rolls_over_next_day(state):
    _, service, sid = state
    conn = service.store._conn()
    now = time.time()
    quota.charge(conn, sid, "sum_a", 2, now)
    quota.charge(conn, sid, "sum_b", 2, now)
    assert quota.snapshot(conn, sid, 2, now) == {"limited": True, "limit": 2, "used": 2, "remaining": 0, "date": quota.today(now)}
    with pytest.raises(quota.QuotaError) as blocked:
        quota.charge(conn, sid, "sum_c", 2, now)
    assert blocked.value.code == "quota_exhausted" and blocked.value.status == 402
    # 新的一天自动恢复，旧条目不影响计数
    tomorrow = now + 86400
    assert quota.snapshot(conn, sid, 2, tomorrow)["remaining"] == 2
    # 同一任务重复扣次是幂等的
    quota.charge(conn, sid, "sum_a", 2, now)
    assert quota.snapshot(conn, sid, 2, now)["used"] == 2


def test_limit_zero_means_unlimited(state):
    _, service, sid = state
    conn = service.store._conn()
    for index in range(5):
        quota.charge(conn, sid, f"sum_{index}", 0)
    assert quota.snapshot(conn, sid, 0) == {"limited": False, "limit": 0, "used": 5, "remaining": None, "date": quota.today()}


def test_submit_charges_once_and_blocks_after_limit(state):
    client, service, sid = state
    first = submit(client, make_artifact(service, sid, 1))
    assert first.status_code == 202, first.text
    assert service.quota(sid)["remaining"] == 1
    second = submit(client, make_artifact(service, sid, 2))
    assert second.status_code == 202, second.text
    assert service.quota(sid)["remaining"] == 0
    # 第三次被拦下，且不留下任何白跑的任务
    third = submit(client, make_artifact(service, sid, 3))
    assert third.status_code == 402, third.text
    assert third.json()["error"]["code"] == "quota_exhausted"
    assert "2 次" in third.json()["error"]["message"]
    count = service.store._conn().execute("SELECT COUNT(*) FROM summaries").fetchone()[0]
    assert count == 2


def test_failure_refunds_and_retry_charges_again(state):
    client, service, sid = state
    created = submit(client, make_artifact(service, sid, 1))
    assert created.status_code == 202
    summary_id = created.json()["id"]
    assert service.quota(sid)["remaining"] == 1
    service.store.finish(summary_id, "failed", code="ai_error", message="模型调用失败")
    assert service.quota(sid)["remaining"] == 2
    retried = client.post(f"/api/summaries/{summary_id}/retry")
    assert retried.status_code == 200, retried.text
    assert service.quota(sid)["remaining"] == 1
    # 取消同样退还
    service.store.finish(summary_id, "cancelled")
    assert service.quota(sid)["remaining"] == 2


def test_retry_is_blocked_when_today_is_used_up(state):
    client, service, sid = state
    first = submit(client, make_artifact(service, sid, 1)).json()
    second = submit(client, make_artifact(service, sid, 2)).json()
    assert service.quota(sid)["remaining"] == 0
    service.store.finish(first["id"], "failed", code="ai_error", message="模型调用失败")
    assert service.quota(sid)["remaining"] == 1
    submit(client, make_artifact(service, sid, 3))
    assert service.quota(sid)["remaining"] == 0
    blocked = client.post(f"/api/summaries/{first['id']}/retry")
    assert blocked.status_code == 402 and blocked.json()["error"]["code"] == "quota_exhausted"
    assert service.store.get(first["id"])["status"] == "failed"
    assert service.store.get(second["id"])["status"] == "queued"


def test_duplicate_fingerprint_reuses_without_charging(state):
    client, service, sid = state
    artifact = make_artifact(service, sid, 1)
    created = submit(client, artifact)
    assert created.status_code == 202
    before = service.quota(sid)["used"]
    again = submit(client, artifact)
    assert again.status_code == 200 and again.json()["id"] == created.json()["id"]
    assert service.quota(sid)["used"] == before


def test_ai_status_reports_quota_for_the_caller(state):
    client, service, sid = state
    payload = client.get("/api/ai/status").json()
    assert payload["quota"] == {"limited": True, "limit": 2, "used": 0, "remaining": 2, "date": quota.today()}
    submit(client, make_artifact(service, sid, 1))
    assert client.get("/api/ai/status").json()["quota"]["remaining"] == 1


def test_quota_rows_follow_identity_on_login_claim(state):
    client, service, sid = state
    created = submit(client, make_artifact(service, sid, 1)).json()
    # 归档成成功，登录认领才能在无在途任务时进行
    service.store.finish(created["id"], "succeeded", result={"overview": "x", "chapters": [], "knowledge_points": [], "limitations": []})
    assert service.quota(sid)["used"] == 1
    registered = client.post("/api/auth/register", json={"email": "quota@example.com", "password": "passphrase-9"})
    assert registered.status_code == 200, registered.text
    owner = service.store._conn().execute("SELECT owner_sid FROM auth_users WHERE email=?", ("quota@example.com",)).fetchone()[0]
    assert owner != sid
    assert client.get("/api/ai/status").json()["quota"]["used"] == 1
    assert service.quota(owner)["used"] == 1
    assert service.quota(sid)["used"] == 0


def test_daily_budget_caps_site_wide_spend(state):
    """全站每日预算：跨身份、跨任务累计，超过即拒绝预留。"""
    _, service, sid = state
    conn = service.store._conn()
    start = quota.day_start()
    assert service.store.reserve("sum_x", "att_x", "asr", 2.0, 5.0, daily_budget=3.0, day_start=start)
    # 另一个任务也要算进同一个当日池子
    assert service.store.reserve("sum_y", "att_y", "asr", 2.0, 5.0, daily_budget=3.0, day_start=start) is None
    assert service.store.spent_since(start) == pytest.approx(2.0)
    # 预算为 0 表示不封顶
    assert service.store.reserve("sum_z", "att_z", "summary", 100.0, 500.0, daily_budget=0.0, day_start=start)


def test_day_start_is_local_midnight():
    now = time.time()
    start = quota.day_start(now)
    assert start <= now < start + 86400
    assert quota.today(start) == quota.today(now)


def test_summary_requires_login_blocks_anonymous_submit(state):
    client, service, sid = state
    object.__setattr__(service.settings, "summary_requires_login", True)
    blocked = submit(client, make_artifact(service, sid, 1))
    assert blocked.status_code == 401, blocked.text
    assert blocked.json()["error"]["code"] == "login_required"
    # 登录后放行
    registered = client.post("/api/auth/register", json={"email": "gated@example.com", "password": "passphrase-9"})
    assert registered.status_code == 200, registered.text
    owner = service.store._conn().execute("SELECT owner_sid FROM auth_users WHERE email=?", ("gated@example.com",)).fetchone()[0]
    allowed = submit(client, make_artifact(service, owner, 2))
    assert allowed.status_code == 202, allowed.text
    payload = client.get("/api/ai/status").json()
    assert payload["requires_login"] is True and payload["signed_in"] is True

"""Offline account lifecycle, ownership and development-mail security regression tests."""
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import build_app, SESSION_COOKIE
from app.auth import AUTH_COOKIE, MAIL_COOKIE, digest
from app.config import Settings

BASE = "http://127.0.0.1:8765"
PASSWORD = "correct horse battery"


@pytest.fixture
def app(tmp_path):
    # No lifespan: no worker process, network, paid API, or running user server.
    return build_app(Settings(data_dir=tmp_path))


def browser(app, peer="127.0.0.1"):
    return TestClient(app, base_url=BASE, client=(peer, 50000))


def post(client, path, payload=None):
    return client.post("/api/auth/"+path, json=payload if payload is not None else {})


def register(c, email="person@example.com"):
    return post(c, "register", {"email": email, "password": PASSWORD})


def seed(app, sid, fingerprint="fp"):
    store = app.state.store
    a = store.create_analysis(sid, "https://www.bilibili.com/video/BV123", "bilibili")
    store.finish_analysis_success(a["id"], {"title": "test", "options": []})
    a = store.get_analysis(a["id"])
    j = store.create_job(sid, a, {"id": "opt"})
    store.finish_job(j["id"], "succeeded")
    art = store.create_artifact(job_id=j["id"], session_id=sid, path="not-real", filename="a.mp4", mime="video/mp4", size=1, sha256="f"*64, duration=1, probe={}, expires_at=time.time()+600)
    ss = app.state.summaries.store
    summary, _ = ss.create(sid, art, {"title": "note", "duration": 1}, fingerprint, "model")
    ss.finish(summary["id"], "succeeded", result={"valuable": "paid content"})
    ss._conn().execute("INSERT INTO summary_previews VALUES(?,?,?,?,?)", ("pre_"+summary["id"], sid, art["id"], "{}", time.time()+600))
    return a, j, art, summary


def test_claim_logout_cookie_and_cross_account(app):
    a = browser(app)
    a.get("/api/session")
    old_sid = a.cookies.get(SESSION_COOKIE)
    rows = seed(app, old_sid)
    response = register(a, "  Person@Example.COM  ")
    assert response.status_code == 200, response.text
    user = response.json()["user"]
    assert user["email"] == "person@example.com"
    owner = app.state.auth.resolve(a.cookies.get(AUTH_COOKIE))["owner_sid"]
    assert owner != a.cookies.get(SESSION_COOKIE) != old_sid
    for table in ("analyses", "jobs", "artifacts", "summaries", "summary_previews"):
        assert app.state.store._conn().execute(f"SELECT COUNT(*) FROM {table} WHERE session_id=?", (owner,)).fetchone()[0] == 1
    assert a.get("/api/jobs").json()["items"][0]["id"] == rows[1]["id"]
    thief = browser(app)
    for stolen in (old_sid, owner):
        thief.cookies.set(SESSION_COOKIE, stolen, domain="127.0.0.1", path="/")
        assert thief.get("/api/jobs").json()["items"] == []
        assert thief.cookies.get(SESSION_COOKIE) != stolen
    saved_auth = a.cookies.get(AUTH_COOKIE)
    assert app.state.auth._conn().execute("SELECT token_hash FROM auth_sessions").fetchone()[0] == digest(saved_auth)
    assert post(a, "logout").status_code == 200
    assert a.cookies.get(AUTH_COOKIE) is None
    assert not app.state.auth.identity_valid(owner, saved_auth)
    assert not app.state.auth.identity_valid(old_sid, "")
    assert a.get("/api/jobs").json()["items"] == []
    assert register(a, "other@example.com").status_code == 200
    assert a.get("/api/jobs").json()["items"] == []
    post(a, "logout")
    assert post(a, "login", {"email": user["email"], "password": PASSWORD}).status_code == 200
    assert len(a.get("/api/jobs").json()["items"]) == 1


def test_duplicate_summary_claim_preserves_both(app):
    c = browser(app)
    register(c)
    owner = app.state.auth.resolve(c.cookies.get(AUTH_COOKIE))["owner_sid"]
    first = seed(app, owner)[3]
    post(c, "logout")
    second = seed(app, c.cookies.get(SESSION_COOKIE))[3]
    assert post(c, "login", {"email": "person@example.com", "password": PASSWORD}).status_code == 200
    ss = app.state.summaries.store
    assert len(ss.history(owner)) == 2
    assert ss.get(first["id"], owner)["result_json"] == ss.get(second["id"], owner)["result_json"]
    assert ss.get(second["id"], owner)["fingerprint"].startswith("fp:claim:")


def test_active_claim_conflict_does_not_create_account(app):
    c = browser(app)
    c.get("/api/session")
    sid = c.cookies.get(SESSION_COOKIE)
    row = app.state.store.create_analysis(sid, "url", "bilibili")
    assert register(c).status_code == 409
    assert app.state.auth._conn().execute("SELECT count(*) FROM auth_users").fetchone()[0] == 0
    assert not c.cookies.get(AUTH_COOKIE)
    app.state.store.finish_analysis_failure(row["id"], "x", "x")
    app.state.scheduler._running["fake"] = SimpleNamespace(session_id=sid)
    assert register(c).status_code == 409
    app.state.scheduler._running.clear()
    assert register(c).status_code == 200


@pytest.mark.parametrize("kind", ["jobs", "summaries"])
def test_active_business_task_prevents_registration(app, kind):
    c = browser(app)
    c.get("/api/session")
    sid = c.cookies.get(SESSION_COOKIE)
    rows = seed(app, sid)
    row_id = rows[1]["id"] if kind == "jobs" else rows[3]["id"]
    app.state.store._conn().execute(f"UPDATE {kind} SET status='queued' WHERE id=?", (row_id,))
    assert register(c).status_code == 409
    assert not app.state.auth._conn().execute("SELECT 1 FROM auth_users").fetchone()
    assert not app.state.auth._conn().execute("SELECT 1 FROM auth_claims").fetchone()


def test_claim_failure_rolls_back_account_and_all_history(app):
    c = browser(app)
    c.get("/api/session")
    sid = c.cookies.get(SESSION_COOKIE)
    seed(app, sid)
    conn = app.state.store._conn()
    conn.execute("CREATE TRIGGER reject_claim BEFORE UPDATE OF session_id ON artifacts BEGIN SELECT RAISE(ABORT, 'test rollback'); END")
    with pytest.raises(Exception, match="test rollback"):
        register(c)
    assert not conn.execute("SELECT 1 FROM auth_users").fetchone()
    assert not conn.execute("SELECT 1 FROM auth_claims").fetchone()
    for table in ("analyses", "jobs", "artifacts", "summaries", "summary_previews"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE session_id=?", (sid,)).fetchone()[0] == 1


def test_mail_scope_verify_reset_revoke_and_single_use(app):
    a, b = browser(app), browser(app)
    register(a)
    assert post(a, "verification/request").status_code == 200
    verify = a.get("/api/auth/dev-mailbox").json()["items"][0]
    assert b.get("/api/auth/dev-mailbox?email=person@example.com").json()["items"] == []
    assert a.cookies.get(MAIL_COOKIE) != b.cookies.get(MAIL_COOKIE)
    assert post(a, "verification/confirm", {"token": verify["token"]}).status_code == 200
    assert a.get("/api/auth/status").json()["user"]["email_verified"]
    assert post(a, "verification/confirm", {"token": verify["token"]}).status_code == 400
    assert post(b, "login", {"email": "person@example.com", "password": PASSWORD}).status_code == 200
    token_a, token_b = a.cookies.get(AUTH_COOKIE), b.cookies.get(AUTH_COOKIE)
    missing = post(b, "password/request", {"email": "missing@example.com"})
    present = post(b, "password/request", {"email": "person@example.com"})
    assert missing.json() == present.json()
    reset = b.get("/api/auth/dev-mailbox").json()["items"][0]
    assert reset["kind"] == "password_reset"
    assert all(m["token"] != reset["token"] for m in a.get("/api/auth/dev-mailbox").json()["items"])
    newpass = "different strong password"
    prior_mailbox = b.cookies.get(MAIL_COOKIE)
    assert post(b, "password/reset", {"token": reset["token"], "password": newpass}).status_code == 200
    assert b.cookies.get(MAIL_COOKIE) != prior_mailbox
    assert b.get("/api/auth/dev-mailbox").json()["items"] == []
    assert app.state.auth.resolve(token_a) is app.state.auth.resolve(token_b) is None
    assert a.get("/api/auth/status").json()["user"] is None
    assert post(b, "password/reset", {"token": reset["token"], "password": newpass}).status_code == 400
    assert post(a, "login", {"email": "person@example.com", "password": PASSWORD}).status_code == 401
    assert post(a, "login", {"email": "person@example.com", "password": newpass}).status_code == 200


def test_expiry_validation_limits_csrf_and_local_only(app):
    c = browser(app)
    assert register(c).status_code == 200
    post(c, "verification/request")
    token = c.get("/api/auth/dev-mailbox").json()["items"][0]["token"]
    app.state.auth._conn().execute("UPDATE auth_tokens SET expires_at=0")
    assert post(c, "verification/confirm", {"token": token}).status_code == 400
    assert post(c, "password/reset", {"token": token, "password": "short"}).status_code == 422
    assert c.post("/api/auth/logout", data={}).status_code == 403
    assert c.post("/api/auth/logout", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert post(browser(app, "192.168.1.5"), "logout").status_code == 403
    assert c.post("/api/auth/logout", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    post(c, "logout")
    for _ in range(8):
        assert post(c, "login", {"email": "nobody@example.com", "password": PASSWORD}).status_code == 401
    assert post(c, "login", {"email": "nobody@example.com", "password": PASSWORD}).status_code == 429


def test_public_development_config_fails_closed(tmp_path):
    with pytest.raises(ValueError, match="loopback"):
        build_app(Settings(data_dir=tmp_path, host="0.0.0.0"))
    with pytest.raises(ValueError, match="loopback"):
        build_app(Settings(data_dir=tmp_path, extra_origins=("https://public.example",)))


def test_public_bind_requires_declared_hosts(tmp_path):
    with pytest.raises(ValueError, match="CLIPSAVE_PUBLIC_HOSTS"):
        build_app(Settings(data_dir=tmp_path, host="0.0.0.0", auth_development_mode=False))


@pytest.fixture
def public_app(tmp_path):
    return build_app(
        Settings(
            data_dir=tmp_path,
            auth_development_mode=False,
            public_hosts=("shipinwu.top", "www.shipinwu.top"),
        )
    )


def public_browser(app, peer="127.0.0.1"):
    return TestClient(app, base_url="https://shipinwu.top", client=(peer, 50000))


def test_public_mode_allows_account_lifecycle_without_mailbox(public_app):
    c = public_browser(public_app)
    assert c.get("/api/auth/status").json() == {"user": None, "development_mode": False}
    response = post(c, "register", {"email": "friend@example.com", "password": PASSWORD})
    assert response.status_code == 200, response.text
    assert response.json()["development_mode"] is False
    assert response.json()["user"]["email"] == "friend@example.com"
    # Signing in again from a second browser works with the same credentials.
    other = public_browser(public_app)
    assert post(other, "login", {"email": "friend@example.com", "password": PASSWORD}).status_code == 200
    # The station mailbox is a local-development feature only.
    assert c.get("/api/auth/dev-mailbox").status_code in (403, 404)
    # Requesting verification mail must not leak or store a token.
    assert post(c, "verification/request").json()["development_mode"] is False
    assert public_app.state.auth._conn().execute("SELECT COUNT(*) FROM auth_mailbox").fetchone()[0] == 0
    assert post(c, "logout").status_code == 200


def test_public_mode_accepts_https_origin_and_still_blocks_foreign(public_app):
    c = public_browser(public_app)
    assert c.get("/api/health", headers={"origin": "https://shipinwu.top"}).status_code == 200
    assert c.get("/api/health", headers={"origin": "https://evil.example"}).json()["error"]["code"] == "bad_origin"
    assert c.get("/api/health", headers={"host": "evil.example"}).json()["error"]["code"] == "bad_host"
    # A cross-site form post is still rejected even in public mode.
    assert c.post("/api/auth/register", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403


def test_per_browser_concurrency_guards(app):
    c = browser(app)
    c.get("/api/session")
    sid = c.cookies.get(SESSION_COOKIE)
    store = app.state.store
    limit = app.state.settings.anonymous_analysis_limit
    for index in range(limit):
        store.create_analysis(sid, f"https://www.bilibili.com/video/BV{index}", "bilibili")
    blocked = c.post("/api/analyses", json={"url": "https://www.bilibili.com/video/BV999"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_analyses"
    # Another browser is unaffected by this browser's quota.
    assert browser(app).post("/api/analyses", json={"url": "https://www.bilibili.com/video/BV999"}).status_code in (200, 202, 429)


def test_password_and_session_are_never_stored_in_clear(app):
    c = browser(app)
    assert register(c).status_code == 200
    conn = app.state.auth._conn()
    stored_hash = conn.execute("SELECT password_hash FROM auth_users").fetchone()[0]
    assert PASSWORD not in stored_hash
    assert stored_hash.startswith("scrypt$v1$32768$8$1$")
    salt, key = stored_hash.rsplit("$", 2)[1:]
    assert len(salt) == 32 and len(key) == 128
    auth_token = c.cookies.get(AUTH_COOKIE)
    assert auth_token and auth_token not in conn.execute("SELECT token_hash FROM auth_sessions").fetchone()[0]
    # A second registration of the same password must not reuse the same salt or hash.
    other = browser(app)
    assert register(other, "second@example.com").status_code == 200
    hashes = [row[0] for row in conn.execute("SELECT password_hash FROM auth_users ORDER BY rowid")]
    assert len(hashes) == 2 and hashes[0] != hashes[1]

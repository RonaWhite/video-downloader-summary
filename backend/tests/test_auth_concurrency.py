"""Identity transitions must wait for in-flight anonymous writes without blocking others.

Every client here runs the app in ONE event loop (httpx ASGITransport), so the
claim/in-flight gate is exercised the way production sees it; separate TestClient
instances each own a portal/loop and would deadlock on a shared asyncio.Condition.
"""
import asyncio
import time

import httpx
import pytest
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.api import build_app, SESSION_COOKIE
from app.auth import AUTH_COOKIE
from app.config import Settings

BASE = "http://127.0.0.1:8765"
PASSWORD = "correct horse battery"


@pytest.fixture
def app(tmp_path):
    return build_app(Settings(data_dir=tmp_path))


def client(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 50000)),
        base_url=BASE,
    )


async def auth(c, path, payload=None):
    return await c.post("/api/auth/" + path, json=payload if payload is not None else {})


def install_slow_route(app, delay=0.6):
    async def slow(request):
        await asyncio.sleep(delay)
        return JSONResponse({"ok": True})

    # The production app mounts the built frontend at "/", so a route appended
    # later would be swallowed by that mount; insert ahead of it instead.
    app.router.routes.insert(0, Route("/api/test-slow", slow))


def seed(app, sid):
    store = app.state.store
    row = store.create_analysis(sid, "https://www.bilibili.com/video/BV1xx", "bilibili")
    store.finish_analysis_success(row["id"], {"title": "test", "options": []})
    return row


def owner_of(app, token):
    return app.state.auth.resolve(token)["owner_sid"]


def test_claim_waits_for_inflight_write_but_other_requests_proceed(app):
    install_slow_route(app)

    async def scenario():
        async with client(app) as c:
            await c.get("/api/session")
            sid = c.cookies.get(SESSION_COOKIE)

            slow = asyncio.create_task(c.get("/api/test-slow"))
            await asyncio.sleep(0.05)  # let the slow call count as in-flight

            claim_start = time.monotonic()
            claim = asyncio.create_task(
                auth(c, "register", {"email": "person@example.com", "password": PASSWORD})
            )
            await asyncio.sleep(0.05)

            other_start = time.monotonic()
            async with client(app) as other:
                other_elapsed = None
                health = await other.get("/api/health")
                other_elapsed = time.monotonic() - other_start

            assert health.status_code == 200
            assert other_elapsed < 0.5, f"ordinary request blocked {other_elapsed:.2f}s by a pending claim"

            await slow
            response = await claim
            claim_elapsed = time.monotonic() - claim_start
            assert response.status_code == 200, response.text
            assert claim_elapsed >= 0.4, f"claim did not wait for the in-flight write ({claim_elapsed:.2f}s)"

            owner = owner_of(app, c.cookies.get(AUTH_COOKIE))
            assert owner != sid
            assert app.state.auth.anonymous_allowed(sid) is False

    asyncio.run(scenario())


def test_parallel_sign_ins_claim_history_exactly_once(app):
    async def scenario():
        async with client(app) as c:
            await c.get("/api/session")
            sid = c.cookies.get(SESSION_COOKIE)
            seed(app, sid)

            first, second = await asyncio.gather(
                auth(c, "register", {"email": "race1@example.com", "password": PASSWORD}),
                auth(c, "register", {"email": "race2@example.com", "password": PASSWORD}),
            )
            codes = sorted([first.status_code, second.status_code])
            assert codes in ([200, 409], [200, 200]), [r.text for r in (first, second)]

            owner = owner_of(app, c.cookies.get(AUTH_COOKIE))
            conn = app.state.store._conn()
            assert conn.execute("SELECT COUNT(*) FROM analyses WHERE session_id=?", (owner,)).fetchone()[0] == 1
            claimed = conn.execute("SELECT COUNT(*) FROM auth_claims").fetchone()[0]
            assert claimed == 1, f"history claimed {claimed} times"

    asyncio.run(scenario())


def test_login_waits_for_inflight_write(app):
    install_slow_route(app)

    async def scenario():
        async with client(app) as owner_client:
            await owner_client.get("/api/session")
            assert (await auth(owner_client, "register", {"email": "owner@example.com", "password": PASSWORD})).status_code == 200
            assert (await auth(owner_client, "logout")).status_code == 200

        async with client(app) as anon:
            await anon.get("/api/session")
            sid = anon.cookies.get(SESSION_COOKIE)
            row = seed(app, sid)

            slow = asyncio.create_task(anon.get("/api/test-slow"))
            await asyncio.sleep(0.05)

            login_start = time.monotonic()
            login = asyncio.create_task(
                auth(anon, "login", {"email": "owner@example.com", "password": PASSWORD})
            )
            response = await login
            login_elapsed = time.monotonic() - login_start
            await slow

            assert response.status_code == 200, response.text
            assert login_elapsed >= 0.4, "login did not wait for the in-flight anonymous request"
            owner = owner_of(app, anon.cookies.get(AUTH_COOKIE))
            assert app.state.store.get_analysis(row["id"])["session_id"] == owner

    asyncio.run(scenario())

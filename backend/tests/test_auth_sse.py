"""Existing SSE streams stop on revoked auth and claimed anonymous identities."""
import asyncio

from starlette.requests import Request

from test_auth import app, browser, post, register
from app.auth import AUTH_COOKIE
from app.api import SESSION_COOKIE


def test_open_event_stream_stops_after_logout_or_claim(app):
    c = browser(app)
    register(c)
    token = c.cookies.get(AUTH_COOKIE)
    owner = app.state.auth.resolve(token)["owner_sid"]
    endpoint = next(r.endpoint for r in app.routes if getattr(r, "path", "") == "/api/events")

    async def check(sid, auth_token, invalidate):
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}
        request = Request({"type": "http", "method": "GET", "path": "/api/events", "headers": [], "state": {"session_id": sid, "auth_token": auth_token}}, receive=receive)
        response = await endpoint(request)
        iterator = response.body_iterator
        assert await anext(iterator) == "retry: 3000\n\n"
        invalidate()
        try:
            await anext(iterator)
        except StopAsyncIteration:
            pass
        else:
            raise AssertionError("revoked SSE stream remained open")
        assert not app.state.scheduler.hub._subscribers

    asyncio.run(check(owner, token, lambda: post(c, "logout")))
    anon = c.cookies.get(SESSION_COOKIE)
    asyncio.run(check(anon, "", lambda: post(c, "login", {"email": "person@example.com", "password": "correct horse battery"})))

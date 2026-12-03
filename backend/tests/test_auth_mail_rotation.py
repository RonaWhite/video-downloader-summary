"""Mailbox capability is browser-local and rotated at each account boundary."""
from test_auth import app, browser, post, register, PASSWORD
from app.auth import MAIL_COOKIE


def test_mailbox_rotates_between_accounts_and_login(app):
    c = browser(app)
    register(c)
    post(c, "verification/request")
    first = c.cookies.get(MAIL_COOKIE)
    assert len(c.get("/api/auth/dev-mailbox").json()["items"]) == 1
    post(c, "logout")
    second = c.cookies.get(MAIL_COOKIE)
    assert first != second
    assert c.get("/api/auth/dev-mailbox").json()["items"] == []
    register(c, "second@example.com")
    third = c.cookies.get(MAIL_COOKIE)
    assert third != second
    post(c, "verification/request")
    assert c.get("/api/auth/dev-mailbox").json()["items"][0]["email"] == "second@example.com"
    post(c, "logout")
    before_login = c.cookies.get(MAIL_COOKIE)
    assert post(c, "login", {"email": "person@example.com", "password": PASSWORD}).status_code == 200
    assert c.cookies.get(MAIL_COOKIE) != before_login
    assert c.get("/api/auth/dev-mailbox").json()["items"] == []

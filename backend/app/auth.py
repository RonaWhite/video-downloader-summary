"""账号与站内信箱。

两种运行形态：

- 本地开发模式（`CLIPSAVE_AUTH_DEVELOPMENT_MODE=1`，默认）：账号、注册、找回密码
  全部可用，验证/重置邮件只写进本浏览器的「站内信箱」，不发送真实邮件；仅限
  loopback 访问。
- 公网试用模式（`=0`）：账号可注册、登录、退出，但站内信箱关闭、真实邮件尚未
  接入，因此没有邮箱验证与找回密码。会话 Cookie 与 CSRF 校验照旧生效。
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .scheduler import SchedulerError
from .storage import Store

AUTH_COOKIE = "clipsave_auth"
MAIL_COOKIE = "clipsave_mailbox"
AUTH_TTL = 30 * 86400
TOKEN_TTL = 1800
SCHEMA = """
CREATE TABLE IF NOT EXISTS auth_users(
 id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
 owner_sid TEXT NOT NULL UNIQUE, email_verified INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS auth_sessions(
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS auth_claims(
 anonymous_sid TEXT PRIMARY KEY, user_id TEXT NOT NULL, claimed_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS auth_tokens(
 token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT NOT NULL,
 expires_at REAL NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS auth_mailbox(
 id TEXT PRIMARY KEY, scope_hash TEXT NOT NULL, kind TEXT NOT NULL, email TEXT NOT NULL,
 token TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL);
"""


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password: str) -> str:
    salt = secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=1, maxmem=64*1024*1024)
    return f"scrypt$v1$32768$8$1${salt}${key.hex()}"


def password_matches(password: str, encoded: str) -> bool:
    try:
        algorithm, version, n, r, p, salt, expected = encoded.split("$")
        if (algorithm, version, n, r, p) != ("scrypt", "v1", "32768", "8", "1"):
            return False
        key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), maxmem=64*1024*1024)
        return hmac.compare_digest(key.hex(), expected)
    except (ValueError, TypeError):
        return False


def loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=128)


class EmailIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=256)


class ResetIn(TokenIn):
    password: str = Field(min_length=10, max_length=128)


def normalize_email(email: str) -> str:
    email = email.strip().casefold()
    if not re.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", email) or len(email) > 254:
        raise SchedulerError("invalid_email", "请输入有效邮箱地址。", 422)
    return email


class Auth(Store):
    def __init__(self, settings, scheduler, summaries):
        super().__init__(settings.db_path)
        self.settings, self.scheduler, self.summaries = settings, scheduler, summaries
        self._conn().executescript(SCHEMA)
        self.rates = defaultdict(deque)
        self.dummy_hash = password_hash(secrets.token_urlsafe(24))

    def anonymous_allowed(self, sid: str) -> bool:
        return not self._conn().execute(
            "SELECT 1 FROM auth_claims WHERE anonymous_sid=? UNION ALL SELECT 1 FROM auth_users WHERE owner_sid=?", (sid, sid)).fetchone()

    def resolve(self, token: str):
        if not token or len(token) > 256:
            return None
        row = self._conn().execute("SELECT u.* FROM auth_users u JOIN auth_sessions s ON u.id=s.user_id WHERE s.token_hash=? AND s.expires_at>?", (digest(token), time.time())).fetchone()
        return dict(row) if row else None

    def identity_valid(self, sid: str, token: str) -> bool:
        if token:
            user = self.resolve(token)
            return bool(user and user["owner_sid"] == sid)
        return self.anonymous_allowed(sid)

    @staticmethod
    def public(user):
        return {"id": user["id"], "email": user["email"], "email_verified": bool(user["email_verified"])} if user else None

    def status(self, user):
        return {"user": self.public(user), "development_mode": self.development}

    @property
    def development(self) -> bool:
        """True only when the built-in station mailbox is usable."""
        return bool(self.settings.auth_development_mode)

    def check_local(self, request):
        """Gate the account routes.

        Development mode stays loopback-only. Public trial mode allows real
        sign-up/sign-in from the configured hostnames; the CSRF check in the
        middleware still applies to every write.
        """
        if not self.settings.auth_development_mode:
            return
        if not request.client or not loopback(request.client.host) or not loopback(request.url.hostname or ""):
            raise SchedulerError("auth_local_only", "开发账号与测试邮箱仅限本机访问。", 403)

    def rate(self, kind, key, limit=8):
        now = time.monotonic()
        q = self.rates[(kind, key)]
        while q and q[0] < now - 900:
            q.popleft()
        if len(q) >= limit:
            raise SchedulerError("auth_rate_limited", "尝试次数过多，请稍后再试。", 429)
        q.append(now)
        # Bound memory used by arbitrary email inputs.
        if len(self.rates) > 10000:
            for k in list(self.rates):
                if not self.rates[k] or self.rates[k][-1] < now - 900:
                    del self.rates[k]

    def active(self, conn, sid):
        for table, states in (("analyses", ("queued", "extracting")), ("jobs", ("queued", "downloading", "postprocessing", "cancelling")), ("summaries", ("queued", "preparing", "transcribing", "aligning", "summarizing", "validating", "cancelling"))):
            marks = ",".join("?" for _ in states)
            if conn.execute(f"SELECT 1 FROM {table} WHERE session_id=? AND status IN ({marks}) LIMIT 1", (sid, *states)).fetchone():
                return True
        if any(r.session_id == sid for r in self.scheduler._running.values()):
            return True
        running = self.summaries.running
        if running:
            row = conn.execute("SELECT session_id FROM summaries WHERE id=?", (running["id"],)).fetchone()
            if row and row[0] == sid:
                return True
        return False

    def establish(self, request, email, password, register):
        conn = self._conn()
        with self.scheduler._lock:
            conn.execute("BEGIN IMMEDIATE")
            try:
                # Check before account creation, password changes or cookie mutations.
                sid = request.state.cookie_sid
                if request.state.user:
                    raise SchedulerError("auth_already_signed_in", "请先退出当前账号。", 409)
                # A double-submitted sign-up would otherwise mint a second account from
                # the same browser: the first request already claimed this anonymous id.
                if getattr(request.state, "identity_stale", False):
                    raise SchedulerError("auth_identity_claimed", "这个浏览器的匿名身份已经注册或登录过，请刷新页面后再试。", 409)
                if self.active(conn, sid):
                    raise SchedulerError("auth_tasks_active", "请等待当前匿名任务结束后再注册或登录。", 409)
                user = conn.execute("SELECT * FROM auth_users WHERE email=?", (email,)).fetchone()
                if register:
                    if user:
                        raise SchedulerError("auth_registration_failed", "该邮箱无法注册，请尝试登录或找回密码。", 409)
                    conn.execute("INSERT INTO auth_users VALUES(?,?,?,?,0,?)", (secrets.token_hex(16), email, password_hash(password), secrets.token_hex(16), time.time()))
                    user = conn.execute("SELECT * FROM auth_users WHERE email=?", (email,)).fetchone()
                elif not password_matches(password, user["password_hash"] if user else self.dummy_hash):
                    raise SchedulerError("auth_invalid_credentials", "邮箱或密码不正确。", 401)
                if not user:
                    raise SchedulerError("auth_invalid_credentials", "邮箱或密码不正确。", 401)
                # The tombstone and every business ownership update commit together.
                if self.anonymous_allowed(sid):
                    owner = user["owner_sid"]
                    for row in conn.execute("SELECT id,fingerprint FROM summaries WHERE session_id=?", (sid,)).fetchall():
                        if conn.execute("SELECT 1 FROM summaries WHERE session_id=? AND fingerprint=?", (owner, row["fingerprint"])).fetchone():
                            conn.execute("UPDATE summaries SET fingerprint=? WHERE id=?", (row["fingerprint"] + ":claim:" + row["id"], row["id"]))
                    for table in ("analyses", "jobs", "artifacts", "summaries", "summary_previews"):
                        conn.execute(f"UPDATE {table} SET session_id=? WHERE session_id=?", (owner, sid))
                    # 免费额度跟着身份走，否则登录后会凭空多出 3 次。
                    conn.execute("UPDATE quota_usage SET owner=? WHERE owner=?", (owner, sid))
                    conn.execute("INSERT INTO auth_claims VALUES(?,?,?)", (sid, user["id"], time.time()))
                token = secrets.token_urlsafe(32)
                conn.execute("INSERT INTO auth_sessions VALUES(?,?,?)", (digest(token), user["id"], time.time()+AUTH_TTL))
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        request.state.cookie_sid = secrets.token_hex(16)
        request.state.mailbox_cookie = secrets.token_hex(32)
        response = JSONResponse(self.status(user))
        response.set_cookie(
            AUTH_COOKIE,
            token,
            httponly=True,
            samesite="lax",
            secure=not self.settings.auth_development_mode,
            max_age=AUTH_TTL,
            path="/",
        )
        return response

    def mailbox_scope(self, request):
        raw = request.cookies.get(MAIL_COOKIE, "")
        if not re.fullmatch(r"[0-9a-f]{64}", raw):
            raw = secrets.token_hex(32)
        request.state.mailbox_cookie = raw
        return digest(raw)

    def mail(self, user, kind, scope):
        now, token = time.time(), secrets.token_urlsafe(32)
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DELETE FROM auth_mailbox WHERE expires_at<?", (now,))
            conn.execute("INSERT INTO auth_tokens VALUES(?,?,?,?,0)", (digest(token), user["id"], kind, now+TOKEN_TTL))
            conn.execute("INSERT INTO auth_mailbox VALUES(?,?,?,?,?,?,?)", (secrets.token_hex(16), scope, kind, user["email"], token, now, now+TOKEN_TTL))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise

    def consume(self, token, kind, password=None):
        conn = self._conn()
        encoded = password_hash(password) if password else None
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM auth_tokens WHERE token_hash=? AND kind=? AND used=0 AND expires_at>?", (digest(token), kind, time.time())).fetchone()
            if not row:
                raise SchedulerError("auth_invalid_token", "链接无效、已使用或已过期，请重新申请。", 400)
            conn.execute("UPDATE auth_tokens SET used=1 WHERE token_hash=?", (digest(token),))
            if kind == "verification":
                conn.execute("UPDATE auth_users SET email_verified=1 WHERE id=?", (row["user_id"],))
            else:
                conn.execute("UPDATE auth_users SET password_hash=? WHERE id=?", (encoded, row["user_id"]))
                conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (row["user_id"],))
                conn.execute("UPDATE auth_tokens SET used=1 WHERE user_id=? AND kind='password_reset'", (row["user_id"],))
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def install_auth_routes(app, auth):
    router = APIRouter(prefix="/api/auth")

    @router.get("/status")
    def status(request: Request):
        return auth.status(request.state.user)

    @router.post("/register")
    def register(payload: Credentials, request: Request):
        email = normalize_email(payload.email)
        auth.rate("register", request.client.host, 12)
        return auth.establish(request, email, payload.password, True)

    @router.post("/login")
    def login(payload: Credentials, request: Request):
        email = normalize_email(payload.email)
        auth.rate("login-ip", request.client.host, 30)
        auth.rate("login-email", email)
        return auth.establish(request, email, payload.password, False)

    @router.post("/logout")
    def logout(request: Request):
        auth._conn().execute("DELETE FROM auth_sessions WHERE token_hash=?", (digest(request.cookies.get(AUTH_COOKIE, "")),))
        request.state.cookie_sid = secrets.token_hex(16)
        request.state.mailbox_cookie = secrets.token_hex(32)
        response = JSONResponse({"ok": True})
        response.delete_cookie(AUTH_COOKIE, path="/", httponly=True, samesite="lax")
        return response

    generic = {"ok": True, "message": "若账号符合条件，邮件已处理；公网试用模式暂不发送真实邮件。", "development_mode": False}

    @router.post("/verification/request")
    def verification_request(request: Request):
        auth.rate("verify", request.client.host, 12)
        if not auth.development:
            # Public trial mode has no mail service; answer generically so the
            # endpoint does not leak which addresses exist.
            return generic
        scope = auth.mailbox_scope(request)
        user = request.state.user
        if user and not user["email_verified"]:
            auth.mail(user, "verification", scope)
        return {**generic, "development_mode": True, "message": "若账号符合条件，开发测试邮件已生成；不会发送真实邮件。"}

    @router.post("/verification/confirm")
    def verification_confirm(payload: TokenIn, request: Request):
        auth.rate("token", request.client.host, 30)
        auth.consume(payload.token, "verification")
        return {"ok": True}

    @router.post("/password/request")
    def password_request(payload: EmailIn, request: Request):
        email = normalize_email(payload.email)
        auth.rate("reset-ip", request.client.host, 20)
        auth.rate("reset-email", email, 5)
        if not auth.development:
            return generic
        scope = auth.mailbox_scope(request)
        user = auth._conn().execute("SELECT * FROM auth_users WHERE email=?", (email,)).fetchone()
        if user:
            auth.mail(user, "password_reset", scope)
        return {**generic, "development_mode": True, "message": "若账号符合条件，开发测试邮件已生成；不会发送真实邮件。"}

    @router.post("/password/reset")
    def password_reset(payload: ResetIn, request: Request):
        auth.rate("token", request.client.host, 30)
        auth.consume(payload.token, "password_reset", payload.password)
        request.state.cookie_sid = secrets.token_hex(16)
        request.state.mailbox_cookie = secrets.token_hex(32)
        response = JSONResponse({"ok": True})
        response.delete_cookie(AUTH_COOKIE, path="/", httponly=True, samesite="lax")
        return response

    @router.get("/dev-mailbox")
    def dev_mailbox(request: Request):
        if not auth.development:
            raise SchedulerError("not_found", "站内信箱仅在本地开发模式可用。", 404)
        scope = auth.mailbox_scope(request)
        rows = auth._conn().execute("SELECT id,kind,email,token,created_at,expires_at FROM auth_mailbox WHERE scope_hash=? AND expires_at>? ORDER BY created_at DESC LIMIT 50", (scope, time.time())).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            for key in ("created_at", "expires_at"):
                item[key] = datetime.fromtimestamp(item[key], timezone.utc).isoformat().replace("+00:00", "Z")
            action = "verify" if item["kind"] == "verification" else "reset"
            item["link"] = f"/?auth_action={action}&token={item['token']}"
            items.append(item)
        return {"items": items, "development_mode": True}

    app.include_router(router)

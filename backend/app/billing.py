"""会员购买（爱发电 / Stripe Checkout）。

设计要点（对应用户确认的方案）：
- 一次性买 30 天，不自动续费。付款成功后从「当前有效期」往后加 30 天。
- 会员权益：学习总结不限次数；视频下载本来就免费、不受影响。
- 金额只由服务端决定，前端传什么都忽略。
- 幂等：同一订单只会兑现一次（订单状态机 pending -> paid），
  支付平台重发通知、用户刷新成功页、狂点按钮都不会重复加时长。
- 安全：Stripe webhook 必须验签；充值成功页只当作「提示」，真正的开通依据是
  验签通过的 webhook 或服务端主动向支付平台查询并确认已付款。

三种运行状态，按配置自动选择（优先级从上到下）：
1. 爱发电：配了 user_id + api_token + plan_id 时启用，走爱发电收银台。
   爱发电不支持回跳参数，所以用「主动查单」确认：下单时把本站订单号塞进
   custom_order_id，用户支付完回到本站后，服务端翻页查订单列表按它匹配。
2. Stripe：配了 STRIPE_SECRET_KEY 时启用，走 Stripe 托管收银台。
3. 本地演示：两者都没配，创建订单后返回一个本地模拟收银台，
   走的是与真实支付完全相同的兑现函数，方便无外网时把全流程测通。
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any

import httpx

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from .dto import iso
from .storage import new_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS billing_orders(
 id TEXT PRIMARY KEY,
 owner TEXT NOT NULL,
 plan_id TEXT NOT NULL,
 days INTEGER NOT NULL,
 amount INTEGER NOT NULL,
 currency TEXT NOT NULL,
 status TEXT NOT NULL,
 provider TEXT NOT NULL,
 session_id TEXT,
 payment_intent TEXT,
 idempotency_key TEXT NOT NULL,
 created_at REAL NOT NULL,
 updated_at REAL NOT NULL,
 paid_at REAL,
 raw_json TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS idx_billing_session ON billing_orders(session_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_billing_idem ON billing_orders(owner, idempotency_key);
CREATE INDEX IF NOT EXISTS idx_billing_owner ON billing_orders(owner, created_at DESC);
CREATE TABLE IF NOT EXISTS billing_memberships(
 owner TEXT PRIMARY KEY,
 plan_id TEXT,
 status TEXT NOT NULL,
 started_at REAL,
 expires_at REAL,
 source TEXT,
 updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS billing_events(
 id TEXT PRIMARY KEY,
 kind TEXT,
 created_at REAL NOT NULL);
"""

# 金额下限/上限（货币最小单位，人民币即分），用于提前拦下配置错误。
MIN_AMOUNT = 50
MAX_AMOUNT = 99_999_999

# 只影响展示；下单价仍以服务端配置为准。
CURRENCY_SYMBOLS = {"cny": "¥", "usd": "$", "hkd": "HK$"}

AFDIAN_API = "https://afdian.com/api/open"
AFDIAN_CHECKOUT = "https://afdian.com/order/create"


class BillingError(Exception):
    """A user-visible billing failure carried to the HTTP layer."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def init(conn) -> None:
    conn.executescript(SCHEMA)


@dataclass(frozen=True)
class Plan:
    id: str
    label: str
    days: int
    amount: int
    currency: str
    note: str

    def public(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "days": self.days,
            "amount": self.amount,
            "currency": self.currency,
            "note": self.note,
            "price": f"{self.amount / 100:.2f}",
            "price_label": f"{CURRENCY_SYMBOLS.get(self.currency, self.currency.upper() + ' ')}"
                           f"{self.amount / 100:.2f}",
        }


def plans_for(settings) -> list[Plan]:
    """Only server-side configuration decides what can be bought and for how much."""
    currency = (settings.billing_currency or "cny").lower()
    amount = max(MIN_AMOUNT, min(MAX_AMOUNT, int(settings.billing_price_30d)))
    return [
        Plan(
            id="pro-30d",
            label="会员 30 天",
            days=30,
            amount=amount,
            currency=currency,
            note="开通后 30 天内学习总结不限次数；视频下载依然免费、不限次数。",
        )
    ]


def find_plan(settings, plan_id: str) -> Plan:
    for plan in plans_for(settings):
        if plan.id == plan_id:
            return plan
    raise BillingError("unknown_plan", "套餐不存在，请刷新页面后重试。", 404)


def membership(conn, owner: str) -> dict | None:
    row = conn.execute("SELECT * FROM billing_memberships WHERE owner=?", (owner,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item["active"] = bool(item.get("expires_at") and item["expires_at"] > time.time())
    return item


def active_membership(conn, owner: str) -> dict | None:
    item = membership(conn, owner)
    return item if item and item["active"] else None


def field(obj: Any, key: str, default: Any = None) -> Any:
    """Read one field from a Stripe object or a plain dict.

    Stripe's SDK objects are not dicts: `.get()` raises AttributeError on them,
    so every read has to go through this helper.
    """
    if obj is None:
        return default
    try:
        if key in obj:
            value = obj[key]
            return default if value is None else value
    except (TypeError, KeyError):
        pass
    return default


class Billing:
    """Order lifecycle plus the single fulfillment function shared by every path."""

    def __init__(self, settings, auth):
        self.settings = settings
        self.auth = auth
        self._conn = auth._conn
        self.afdian = bool(
            settings.afdian_user_id and settings.afdian_api_token and settings.afdian_plan_id
        )
        self.mock = not self.afdian and not bool(settings.stripe_secret_key)
        self._stripe = None

    @property
    def provider(self) -> str:
        if self.afdian:
            return "afdian"
        return "mock" if self.mock else "stripe"

    def init_tables(self) -> None:
        init(self._conn())

    def is_member(self, session: str) -> bool:
        """Single source of truth for「这个身份现在是不是会员」。"""
        if not session:
            return False
        return bool(active_membership(self._conn(), session))

    # ---- Stripe plumbing -------------------------------------------------
    def stripe(self):
        if self._stripe is None:
            import stripe as stripe_sdk

            stripe_sdk.api_key = self.settings.stripe_secret_key
            stripe_sdk.max_network_retries = 2
            self._stripe = stripe_sdk
        return self._stripe

    def status(self, session: str) -> dict:
        item = membership(self._conn(), session)
        plan = plans_for(self.settings)[0]
        return {
            "mock": self.mock,
            "provider": self.provider,
            "currency": plan.currency,
            "plans": [plan.public() for plan in plans_for(self.settings)],
            "member": bool(item and item["active"]),
            "expires_at": iso(item["expires_at"]) if item else None,
            "plan_id": item["plan_id"] if item else None,
            "webhook_configured": bool(self.settings.stripe_webhook_secret),
        }

    # ---- Orders ----------------------------------------------------------
    def order(self, order_id: str, session: str) -> dict:
        row = self._conn().execute("SELECT * FROM billing_orders WHERE id=?", (order_id,)).fetchone()
        if not row or row["owner"] != session:
            raise BillingError("order_not_found", "订单不存在。", 404)
        return dict(row)

    def create(self, owner: str, plan_id: str, idempotency_key: str | None, base: str) -> dict:
        plan = find_plan(self.settings, plan_id)
        conn = self._conn()
        # An order lives for 30 minutes; a stale pending order must not block a new try.
        key = (idempotency_key or "").strip()[:255]
        if not key:
            key = secrets.token_hex(16)
        now = time.time()
        conn.execute("BEGIN IMMEDIATE")
        try:
            prior = conn.execute(
                "SELECT * FROM billing_orders WHERE owner=? AND idempotency_key=?", (owner, key)
            ).fetchone()
            if prior and prior["status"] == "pending" and now - prior["created_at"] < 1800:
                conn.execute("COMMIT")
                return dict(prior)
            order_id = new_id("ord")
            conn.execute(
                "INSERT INTO billing_orders(id, owner, plan_id, days, amount, currency, status,"
                " provider, session_id, payment_intent, idempotency_key, created_at, updated_at,"
                " paid_at, raw_json) VALUES(?,?,?,?,?,?,'pending',?,NULL,NULL,?,?,?,NULL,NULL)",
                (order_id, owner, plan.id, plan.days, plan.amount, plan.currency,
                 self.provider, key, now, now),
            )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        if self._reuse_url(order_id):
            return dict(conn.execute("SELECT * FROM billing_orders WHERE id=?", (order_id,)).fetchone())
        if self.afdian:
            return self._start_afdian(order_id, plan)
        if self.mock:
            return dict(conn.execute("SELECT * FROM billing_orders WHERE id=?", (order_id,)).fetchone())
        return self._start_stripe(order_id, plan, owner, base)

    def _reuse_url(self, order_id: str) -> bool:
        """Pending order that already has a checkout URL: hand back the same one.

        Idempotent retries must not create a second payment link for one order.
        """
        row = self._conn().execute(
            "SELECT raw_json FROM billing_orders WHERE id=? AND status='pending'", (order_id,)
        ).fetchone()
        if not row or not row["raw_json"]:
            return False
        try:
            return bool(json.loads(row["raw_json"]).get("url"))
        except ValueError:
            return False

    # ---- 爱发电 ----------------------------------------------------------
    def _afdian_sign(self, params: str, ts: int) -> str:
        raw = (
            f"{self.settings.afdian_api_token}params{params}ts{ts}"
            f"user_id{self.settings.afdian_user_id}"
        )
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def _afdian_call(self, endpoint: str, query: dict, timeout: float = 12.0) -> dict:
        """One signed call to 爱发电's open API.

        `params` must be sent as the exact same JSON string that was signed,
        so the payload is built once and reused verbatim.
        """
        params = json.dumps(query, ensure_ascii=False, separators=(",", ":"))
        ts = int(time.time())
        payload = {
            "user_id": self.settings.afdian_user_id,
            "params": params,
            "ts": ts,
            "sign": self._afdian_sign(params, ts),
        }
        try:
            res = httpx.post(f"{AFDIAN_API}/{endpoint}", json=payload, timeout=timeout)
            res.raise_for_status()
            body = res.json()
        except Exception as exc:  # noqa: BLE001 - surfaced as a structured error
            raise BillingError("afdian_error", f"连接爱发电失败：{exc}", 502) from None
        if int(body.get("ec") or 0) != 200:
            raise BillingError(
                "afdian_error",
                f"爱发电返回错误：{body.get('em') or '未知错误'}",
                502,
            )
        return body

    def _start_afdian(self, order_id: str, plan: Plan) -> dict:
        url = (
            f"{AFDIAN_CHECKOUT}?plan_id={self.settings.afdian_plan_id}"
            f"&product_type=0&month=1&custom_order_id={order_id}"
        )
        conn = self._conn()
        conn.execute(
            "UPDATE billing_orders SET updated_at=?, raw_json=? WHERE id=?",
            (time.time(), json.dumps({"url": url}, ensure_ascii=False), order_id),
        )
        order = dict(conn.execute("SELECT * FROM billing_orders WHERE id=?", (order_id,)).fetchone())
        order["checkout_url"] = url
        return order

    def confirm_afdian(self, order_id: str, owner: str) -> dict:
        """问爱发电「这笔本站订单付钱了没」，付了才发会员。

        爱发电没有按 custom_order_id 查询的接口，只能翻页拉订单列表再匹配。
        用户可能刚付款，爱发电侧还有延迟，所以只回「还在确认中」不报错。
        """
        row = self.order(order_id, owner)
        if row["provider"] != "afdian":
            raise BillingError("wrong_provider", "这笔订单不是爱发电订单。", 400)
        if row["status"] == "paid":
            item = membership(self._conn(), owner)
            return {
                "order_id": order_id, "status": "paid",
                "member": bool(item and item["active"]),
                "expires_at": iso(item["expires_at"]) if item else None,
            }
        for page in range(1, 6):
            body = self._afdian_call("query-order", {"page": page})
            data = body.get("data") or {}
            for item in data.get("list") or []:
                if str(item.get("custom_order_id") or "") != order_id:
                    continue
                if int(item.get("status") or 0) != 2:
                    break
                result = self.fulfill(
                    order_id,
                    str(item.get("out_trade_no") or "") or None,
                    str(item.get("out_trade_no") or "") or None,
                )
                result["status"] = "paid"
                return result
            if page >= int(data.get("total_page") or 0):
                break
        return {"order_id": order_id, "status": "pending", "member": False, "expires_at": None}

    def _start_stripe(self, order_id: str, plan: Plan, owner: str, base: str) -> dict:
        stripe = self.stripe()
        user = self._conn().execute(
            "SELECT u.* FROM auth_users u WHERE u.owner_sid=?", (owner,)
        ).fetchone()
        params: dict[str, Any] = {
            "mode": "payment",
            "line_items": [{
                "price_data": {
                    "currency": plan.currency,
                    "product_data": {"name": f"视频坞 {plan.label}"},
                    "unit_amount": plan.amount,
                },
                "quantity": 1,
            }],
            "success_url": f"{base}/?billing=success&session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{base}/?billing=cancel",
            "client_reference_id": order_id,
            "metadata": {"order_id": order_id, "owner": owner, "plan_id": plan.id},
        }
        if user:
            params["customer_email"] = user["email"]
        try:
            session = stripe.checkout.Session.create(
                **params,
                # Persisted on the order row, so retries across restarts reuse the same key.
                idempotency_key=f"clipsave-{order_id}",
            )
        except Exception as exc:  # noqa: BLE001 - surfaced as a structured error
            self._fail_order(order_id, str(exc))
            raise BillingError("stripe_error", f"创建支付页面失败：{exc}", 502) from None
        conn = self._conn()
        conn.execute(
            "UPDATE billing_orders SET session_id=?, updated_at=?, raw_json=? WHERE id=?",
            (session["id"], time.time(), json.dumps({"url": session["url"]}, ensure_ascii=False), order_id),
        )
        order = dict(conn.execute("SELECT * FROM billing_orders WHERE id=?", (order_id,)).fetchone())
        order["checkout_url"] = session["url"]
        return order

    def _fail_order(self, order_id: str, reason: str) -> None:
        conn = self._conn()
        conn.execute(
            "UPDATE billing_orders SET status='failed', updated_at=?, raw_json=? WHERE id=? AND status='pending'",
            (time.time(), json.dumps({"error": reason[:500]}, ensure_ascii=False), order_id),
        )

    # ---- Fulfillment (the only place that grants membership) -------------
    def fulfill(self, order_id: str, session_id: str | None, payment_intent: str | None) -> dict:
        """Grant the membership exactly once for this order.

        Called from the verified webhook, the success-page confirmation and the
        offline mock checkout. All three converge here, so they cannot diverge.
        """
        conn = self._conn()
        conn.execute("BEGIN IMMEDIATE")
        try:
            row = conn.execute("SELECT * FROM billing_orders WHERE id=?", (order_id,)).fetchone()
            if not row:
                raise BillingError("order_not_found", "订单不存在。", 404)
            now = time.time()
            if row["status"] != "paid":
                if session_id and not row["session_id"]:
                    conn.execute("UPDATE billing_orders SET session_id=? WHERE id=?", (session_id, order_id))
                conn.execute(
                    "UPDATE billing_orders SET status='paid', payment_intent=?, paid_at=?, updated_at=? WHERE id=?",
                    (payment_intent, now, now, order_id),
                )
                current = conn.execute(
                    "SELECT * FROM billing_memberships WHERE owner=?", (row["owner"],)
                ).fetchone()
                base = now
                if current and current["expires_at"] and current["expires_at"] > now:
                    base = current["expires_at"]
                expires = base + int(row["days"]) * 86400
                conn.execute(
                    "INSERT INTO billing_memberships VALUES(?,?,?,?,?,?,?)"
                    " ON CONFLICT(owner) DO UPDATE SET plan_id=excluded.plan_id, status='active',"
                    " expires_at=excluded.expires_at, source=excluded.source, updated_at=excluded.updated_at",
                    (row["owner"], row["plan_id"], "active", now, expires, row["provider"], now),
                )
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        item = membership(conn, row["owner"]) or {}
        return {
            "order_id": order_id,
            "member": bool(item.get("active")),
            "expires_at": iso(item.get("expires_at")),
        }

    def expire(self, order_id: str) -> None:
        conn = self._conn()
        conn.execute(
            "UPDATE billing_orders SET status='expired', updated_at=? WHERE id=? AND status='pending'",
            (time.time(), order_id),
        )

    # ---- Confirmation paths ---------------------------------------------
    def confirm_session(self, session_id: str, owner: str) -> dict:
        """Ask Stripe what really happened, then fulfill. Used by the success page."""
        conn = self._conn()
        row = conn.execute("SELECT * FROM billing_orders WHERE session_id=?", (session_id,)).fetchone()
        if not row:
            raise BillingError("order_not_found", "找不到这笔订单。", 404)
        if row["owner"] != owner:
            raise BillingError("order_not_found", "找不到这笔订单。", 404)
        if row["status"] == "paid":
            item = membership(conn, owner)
            return {"order_id": row["id"], "member": bool(item and item["active"]),
                    "expires_at": iso(item["expires_at"]) if item else None, "status": "paid"}
        try:
            session = self.stripe().checkout.Session.retrieve(session_id)
        except Exception as exc:  # noqa: BLE001
            raise BillingError("stripe_error", f"查询支付结果失败：{exc}", 502) from None
        status = field(session, "status")
        if status == "expired":
            self.expire(row["id"])
            raise BillingError("order_expired", "支付已超时，请重新下单。", 409)
        if field(session, "payment_status") != "paid":
            if status == "complete":
                # Delayed payment methods: completed but not settled yet.
                raise BillingError("payment_pending", "支付正在确认中，稍后刷新即可。", 409)
            raise BillingError("payment_pending", "还未收到付款，请完成支付后刷新。", 409)
        result = self.fulfill(row["id"], session_id, field(session, "payment_intent"))
        result["status"] = "paid"
        return result

    def handle_event(self, payload: bytes, signature: str | None) -> dict:
        """Verify, deduplicate, then dispatch one Stripe event."""
        secret = self.settings.stripe_webhook_secret
        if not secret:
            raise BillingError("webhook_not_configured", "未配置 webhook 签名密钥。", 503)
        stripe = self.stripe()
        try:
            event = stripe.Webhook.construct_event(payload, signature, secret)
        except Exception as exc:  # noqa: BLE001 - signature/payload errors are both 400
            raise BillingError("bad_signature", f"webhook 验签失败：{exc}", 400) from None
        event_id = event["id"]
        kind = event["type"]
        conn = self._conn()
        # Deduplicate only AFTER the signature check: an attacker must not be able
        # to pre-insert ids and mute real events.
        if conn.execute("SELECT 1 FROM billing_events WHERE id=?", (event_id,)).fetchone():
            return {"ok": True, "duplicate": True}
        handled = False
        obj = field(field(event, "data") or {}, "object") or {}
        if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            meta = field(obj, "metadata") or {}
            order_id = field(obj, "order_id", None) or field(meta, "order_id") or field(obj, "client_reference_id")
            if order_id and field(obj, "payment_status") == "paid":
                self.fulfill(order_id, field(obj, "id"), field(obj, "payment_intent"))
                handled = True
        elif kind == "checkout.session.expired":
            meta = field(obj, "metadata") or {}
            order_id = field(meta, "order_id") or field(obj, "client_reference_id")
            if order_id:
                self.expire(order_id)
                handled = True
        elif kind in ("charge.refunded",):
            # Refunds are a manual decision; record them without touching membership.
            handled = False
        conn.execute("INSERT OR IGNORE INTO billing_events VALUES(?,?,?)", (event_id, kind, time.time()))
        return {"ok": True, "duplicate": False, "handled": handled}

    def mock_pay(self, order_id: str, owner: str) -> dict:
        if not self.mock:
            raise BillingError("mock_disabled", "当前已接入真实支付，模拟支付不可用。", 403)
        row = self.order(order_id, owner)
        if row["status"] == "paid":
            item = membership(self._conn(), owner)
            return {
                "order_id": order_id,
                "member": True,
                "expires_at": iso(item["expires_at"]) if item else None,
            }
        return self.fulfill(order_id, None, None)


def install_billing_routes(app, billing: Billing):
    router = APIRouter(prefix="/api/billing")

    def require_user(request: Request) -> dict:
        user = request.state.user
        if not user:
            raise BillingError("login_required", "会员绑在账号上，先登录再开通。", 401)
        return user

    @router.get("/status")
    def status(request: Request):
        return billing.status(request.state.session_id)

    @router.post("/checkout")
    def checkout(payload: dict, request: Request):
        user = require_user(request)
        billing.auth.rate("billing", user["id"], 12)
        plan_id = str((payload or {}).get("plan_id") or "pro-30d")[:64]
        key = (payload or {}).get("idempotency_key")
        base = billing.settings.billing_base or f"http://{billing.settings.host}:{billing.settings.port}"
        order = billing.create(user["owner_sid"], plan_id, key, base)
        body = {
            "order_id": order["id"],
            "mode": order["provider"],
            "amount": order["amount"],
            "currency": order["currency"],
        }
        if billing.mock:
            body["mock"] = True
        else:
            url = order.get("checkout_url")
            if not url:
                again = billing._conn().execute(
                    "SELECT raw_json FROM billing_orders WHERE id=?", (order["id"],)
                ).fetchone()
                url = (json.loads(again["raw_json"] or "{}").get("url") if again else None)
            body["checkout_url"] = url
        return body

    @router.post("/orders/{order_id}/confirm-afdian")
    def confirm_afdian(order_id: str, request: Request):
        user = require_user(request)
        # Each check fans out to 爱发电's order list; keep a single client from
        # hammering their API (and us) by reloading the page in a loop.
        billing.auth.rate("afdian", user["id"], 20)
        return billing.confirm_afdian(order_id, user["owner_sid"])

    @router.post("/orders/{order_id}/mock-pay")
    def mock_pay(order_id: str, request: Request):
        user = require_user(request)
        return billing.mock_pay(order_id, user["owner_sid"])

    @router.post("/confirm")
    def confirm(payload: dict, request: Request):
        user = require_user(request)
        session_id = str((payload or {}).get("session_id") or "")[:128]
        if not session_id.startswith("cs_"):
            raise BillingError("invalid_session", "支付会话无效。", 400)
        return billing.confirm_session(session_id, user["owner_sid"])

    @router.post("/webhook")
    async def webhook(request: Request):
        # The raw body is mandatory: re-serialising the JSON breaks the signature.
        payload = await request.body()
        result = billing.handle_event(payload, request.headers.get("stripe-signature"))
        return JSONResponse(result)

    @router.get("/orders/{order_id}")
    def order_detail(order_id: str, request: Request):
        row = billing.order(order_id, request.state.session_id)
        return {"order_id": row["id"], "status": row["status"], "amount": row["amount"],
                "currency": row["currency"], "days": row["days"]}

    app.include_router(router)

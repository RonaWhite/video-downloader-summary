"""会员购买（离线模拟模式）的端到端行为。

这些测试不需要任何 Stripe 网络请求：没有配置 `stripe_secret_key` 时会话进入
mock 模式，走的是与真实 webhook 完全相同的 `Billing.fulfill`。
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import billing as billing_module
from app.api import build_app
from app.config import Settings


def make_app(tmp_path: Path, **overrides):
    settings = Settings(data_dir=tmp_path / "runtime", summary_free_daily=3, **overrides)
    app = build_app(settings)
    return app, TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))


def sign_up(client: TestClient, email: str = "buyer@example.com") -> None:
    """注册 → 申请验证邮件 → 从开发信箱取 token 确认。

    注册本身不发信，需要再调 verification/request；这里全程走站内开发信箱，
    不依赖任何本地邮件服务。
    """
    res = client.post("/api/auth/register", json={"email": email, "password": "Passw0rd!2026"})
    assert res.status_code == 200, res.text
    assert client.post("/api/auth/verification/request", json={}).status_code == 200
    box = client.get("/api/auth/dev-mailbox").json()
    mail = [m for m in box["items"] if m["kind"] == "verification"][-1]
    assert client.post("/api/auth/verification/confirm", json={"token": mail["token"]}).status_code == 200


def test_checkout_requires_login(tmp_path: Path):
    _, client = make_app(tmp_path)
    assert client.post("/api/billing/checkout", json={}).status_code == 401
    assert client.post("/api/billing/confirm", json={"session_id": "cs_test"}).status_code == 401


def test_status_reports_plan_and_mock_mode(tmp_path: Path):
    _, client = make_app(tmp_path)
    body = client.get("/api/billing/status").json()
    assert body["mock"] is True
    assert body["provider"] == "mock"
    assert body["member"] is False
    assert body["plans"][0]["id"] == "pro-30d"
    assert body["plans"][0]["days"] == 30
    assert body["plans"][0]["amount"] == 1499  # 服务端定价，忽略前端传值
    assert body["plans"][0]["currency"] == "cny"
    assert body["plans"][0]["price_label"] == "¥14.99"


def stamp(value: str) -> float:
    """API 对外给 ISO 时间字符串，测试内部换算成时间戳再比大小。"""
    return datetime.fromisoformat(value).timestamp()


def webhook_payload(event_id: str, kind: str, order_id: str, **fields) -> bytes:
    """Build a Stripe-shaped event body without hand-counting JSON braces."""
    session = {"id": f"cs_{event_id}", "object": "checkout.session",
               "client_reference_id": order_id, "metadata": {"order_id": order_id}}
    session.update(fields)
    return json.dumps({
        "id": event_id, "object": "event", "type": kind,
        "data": {"object": session},
    }).encode()


def test_mock_purchase_grants_membership_once(tmp_path: Path):
    _, client = make_app(tmp_path)
    sign_up(client)

    created = client.post("/api/billing/checkout", json={"plan_id": "pro-30d"}).json()
    assert created["mock"] is True
    order_id = created["order_id"]

    paid = client.post(f"/api/billing/orders/{order_id}/mock-pay").json()
    assert paid["member"] is True
    expires = paid["expires_at"]
    # 对外统一给 ISO 8601，前端不用猜单位。
    assert expires == datetime.fromisoformat(expires).isoformat()
    assert stamp(expires) > time.time() + 29 * 86400

    # 重复支付同一个订单不能重复加时长（幂等）。
    again = client.post(f"/api/billing/orders/{order_id}/mock-pay").json()
    assert again["expires_at"] == expires

    status = client.get("/api/billing/status").json()
    assert status["member"] is True
    assert status["expires_at"] == expires


def test_second_purchase_extends_from_current_expiry(tmp_path: Path):
    _, client = make_app(tmp_path)
    sign_up(client)
    first = client.post("/api/billing/checkout", json={}).json()
    expiry = client.post(f"/api/billing/orders/{first['order_id']}/mock-pay").json()["expires_at"]

    second = client.post("/api/billing/checkout", json={}).json()
    later = client.post(f"/api/billing/orders/{second['order_id']}/mock-pay").json()["expires_at"]
    # 从「当前有效期」往后接续，而不是从现在重算，避免用户吃亏。
    assert abs((stamp(later) - stamp(expiry)) - 30 * 86400) < 5


def test_idempotency_key_reuses_pending_order(tmp_path: Path):
    _, client = make_app(tmp_path)
    sign_up(client)
    a = client.post("/api/billing/checkout", json={"idempotency_key": "same-key-123"}).json()
    b = client.post("/api/billing/checkout", json={"idempotency_key": "same-key-123"}).json()
    assert a["order_id"] == b["order_id"]


def test_order_is_scoped_to_its_owner(tmp_path: Path):
    _, client = make_app(tmp_path)
    sign_up(client, "a@example.com")
    order = client.post("/api/billing/checkout", json={}).json()
    client.post("/api/auth/logout", json={})
    sign_up(client, "b@example.com")
    # 别人的订单既看不到也付不了。
    assert client.post(f"/api/billing/orders/{order['order_id']}/mock-pay").status_code == 404
    assert client.get(f"/api/billing/orders/{order['order_id']}").status_code == 404


def test_member_quota_is_unlimited(tmp_path: Path):
    app, client = make_app(tmp_path)
    sign_up(client)
    before = client.get("/api/ai/status").json()["quota"]
    assert before["limited"] is True and before["remaining"] == 3

    order = client.post("/api/billing/checkout", json={}).json()
    client.post(f"/api/billing/orders/{order['order_id']}/mock-pay")

    after = client.get("/api/ai/status").json()["quota"]
    assert after["limited"] is False
    assert after["member"] is True
    assert after["remaining"] is None


def test_webhook_without_secret_is_rejected(tmp_path: Path):
    _, client = make_app(tmp_path)
    res = client.post("/api/billing/webhook", content=b"{}", headers={"stripe-signature": "t=1,v1=abc"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "webhook_not_configured"


def test_webhook_rejects_bad_signature(tmp_path: Path):
    _, client = make_app(tmp_path, stripe_webhook_secret="whsec_test_secret")
    res = client.post(
        "/api/billing/webhook",
        content=b'{"id":"evt_1","type":"checkout.session.completed"}',
        headers={"stripe-signature": "t=1,v1=deadbeef"},
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "bad_signature"


def test_valid_webhook_fulfills_and_deduplicates(tmp_path: Path):
    app, client = make_app(tmp_path, stripe_webhook_secret="whsec_test_secret")
    sign_up(client)
    order = client.post("/api/billing/checkout", json={}).json()
    order_id = order["order_id"]

    # 用 SDK 生成真实签名，验证「验签 → 兑现 → 去重」整条链路。
    stripe = app.state.billing.stripe()
    payload = webhook_payload(
        "evt_test_1", "checkout.session.completed", order_id,
        payment_status="paid", payment_intent="pi_test_1",
    )
    signature = stripe.WebhookSignature.generate_signature_header(payload.decode(), "whsec_test_secret")

    first = client.post("/api/billing/webhook", content=payload, headers={"stripe-signature": signature})
    assert first.status_code == 200
    assert first.json() == {"ok": True, "duplicate": False, "handled": True}

    # Stripe 会重发同一个事件：必须 200 且不再加时长。
    expiry = client.get("/api/billing/status").json()["expires_at"]
    second = client.post("/api/billing/webhook", content=payload, headers={"stripe-signature": signature})
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert client.get("/api/billing/status").json()["expires_at"] == expiry


def test_webhook_ignores_unpaid_session(tmp_path: Path):
    app, client = make_app(tmp_path, stripe_webhook_secret="whsec_test_secret")
    sign_up(client)
    order = client.post("/api/billing/checkout", json={}).json()
    payload = webhook_payload(
        "evt_test_2", "checkout.session.completed", order["order_id"], payment_status="unpaid"
    )
    signature = app.state.billing.stripe().WebhookSignature.generate_signature_header(
        payload.decode(), "whsec_test_secret"
    )
    res = client.post("/api/billing/webhook", content=payload, headers={"stripe-signature": signature})
    assert res.status_code == 200
    assert res.json()["handled"] is False
    assert client.get("/api/billing/status").json()["member"] is False


def test_expired_session_marks_order_expired(tmp_path: Path):
    app, client = make_app(tmp_path, stripe_webhook_secret="whsec_test_secret")
    sign_up(client)
    order = client.post("/api/billing/checkout", json={}).json()
    payload = webhook_payload("evt_test_3", "checkout.session.expired", order["order_id"])
    signature = app.state.billing.stripe().WebhookSignature.generate_signature_header(payload.decode(), "whsec_test_secret")
    client.post("/api/billing/webhook", content=payload, headers={"stripe-signature": signature})
    detail = client.get(f"/api/billing/orders/{order['order_id']}").json()
    assert detail["status"] == "expired"


def test_mock_pay_is_disabled_with_real_key(tmp_path: Path):
    _, client = make_app(tmp_path, stripe_secret_key="sk_test_dummy")
    sign_up(client)
    assert client.get("/api/billing/status").json()["mock"] is False
    # 真实模式下不允许白拿会员。
    assert client.post("/api/billing/orders/ord_fake/mock-pay").status_code == 403


def test_amount_bounds_are_enforced(tmp_path: Path):
    _, client = make_app(tmp_path, billing_price_30d=1)  # 低于 Stripe 最小值
    plan = client.get("/api/billing/status").json()["plans"][0]
    assert plan["amount"] == billing_module.MIN_AMOUNT


AFDIAN = dict(afdian_user_id="u1", afdian_api_token="t1", afdian_plan_id="a" * 32)


def test_afdian_provider_takes_priority(tmp_path: Path):
    app, client = make_app(tmp_path, **AFDIAN)
    body = client.get("/api/billing/status").json()
    assert body["provider"] == "afdian"
    assert body["mock"] is False
    # 有爱发电配置时，本地演示按钮必须不可用。
    assert app.state.billing.mock is False


def test_afdian_checkout_links_site_order_id(tmp_path: Path):
    _, client = make_app(tmp_path, **AFDIAN)
    sign_up(client)
    order = client.post("/api/billing/checkout", json={}).json()
    assert order["mode"] == "afdian"
    url = order["checkout_url"]
    assert url.startswith("https://afdian.com/order/create?")
    assert f"custom_order_id={order['order_id']}" in url
    assert f"plan_id={'a' * 32}" in url
    assert "product_type=0" in url


def test_afdian_confirm_grants_membership_when_paid(tmp_path: Path):
    app, client = make_app(tmp_path, **AFDIAN)
    sign_up(client)
    order = client.post("/api/billing/checkout", json={}).json()
    order_id = order["order_id"]
    billing = app.state.billing

    def fake(endpoint: str, query: dict, timeout: float = 12.0) -> dict:
        assert endpoint == "query-order" and query == {"page": 1}
        return {
            "ec": 200, "em": "ok",
            "data": {"total_page": 1, "list": [
                {"custom_order_id": "someone-else", "status": 2, "out_trade_no": "1"},
                {"custom_order_id": order_id, "status": 2, "out_trade_no": "20260101000000000001"},
            ]},
        }

    billing._afdian_call = fake  # type: ignore[method-assign]
    paid = client.post(f"/api/billing/orders/{order_id}/confirm-afdian").json()
    assert paid["status"] == "paid" and paid["member"] is True
    assert stamp(paid["expires_at"]) > time.time() + 29 * 86400

    # 再次确认不会重复加时长。
    again = client.post(f"/api/billing/orders/{order_id}/confirm-afdian").json()
    assert again["expires_at"] == paid["expires_at"]


def test_afdian_confirm_stays_pending_before_payment(tmp_path: Path):
    app, client = make_app(tmp_path, **AFDIAN)
    sign_up(client)
    order = client.post("/api/billing/checkout", json={}).json()

    app.state.billing._afdian_call = lambda *a, **k: {  # type: ignore[method-assign]
        "ec": 200, "em": "ok", "data": {"total_page": 2, "list": []},
    }
    result = client.post(f"/api/billing/orders/{order['order_id']}/confirm-afdian").json()
    assert result["status"] == "pending" and result["member"] is False
    assert client.get("/api/billing/status").json()["member"] is False


def test_afdian_does_not_allow_mock_pay(tmp_path: Path):
    app, client = make_app(tmp_path, **AFDIAN)
    sign_up(client)
    order = client.post("/api/billing/checkout", json={}).json()
    assert client.post(f"/api/billing/orders/{order['order_id']}/mock-pay").status_code == 403

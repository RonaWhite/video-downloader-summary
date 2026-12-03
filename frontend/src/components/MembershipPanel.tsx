import { useEffect, useRef, useState } from "react";
import {
  confirmCheckout, consumeBillingReturn, getBillingStatus, mockPayOrder,
  newIdempotencyKey, startCheckout,
} from "../billingApi";
import type { BillingStatus } from "../billingApi";
import { getAuthStatus } from "../authApi";

function describe(error: unknown) {
  return error instanceof Error ? error.message : "操作失败，请重试。";
}

function until(iso: string | null) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("zh-CN", { year: "numeric", month: "long", day: "numeric" });
}

/**
 * Membership purchase: one-off 30-day plan, no auto-renewal.
 *
 * Three states share one backend fulfillment path:
 *   mock   — no Stripe key configured, a local "pay" button stands in for the
 *            hosted checkout page so the whole flow can be exercised offline.
 *   stripe — a real Checkout Session; we only redirect to Stripe's hosted page.
 *   return — Stripe sends the browser back with ?billing=success&session_id=…
 *            and we ask the server to verify the session before showing success.
 */
export function MembershipPanel() {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [mockOrder, setMockOrder] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef(false);
  const returned = useRef(false);

  async function refresh() {
    try {
      const next = await getBillingStatus();
      setStatus(next);
      setError("");
      return next;
    } catch (e) {
      setError(describe(e));
      return null;
    }
  }

  useEffect(() => {
    void getAuthStatus()
      .then((result) => setSignedIn(Boolean(result.user)))
      .catch(() => setSignedIn(null));
    void refresh();
  }, []);

  // Stripe's return trip happens on a full page load, so this runs once on mount.
  useEffect(() => {
    if (returned.current) return;
    returned.current = true;
    const result = consumeBillingReturn();
    if (!result) return;
    setOpen(true);
    if (result.state === "cancel") {
      setMessage("已取消支付，没有扣款。需要时可以重新开通。");
      return;
    }
    if (!result.sessionId) {
      setError("没有收到支付会话编号，请重新开通；若已付款，请联系客服核对。");
      return;
    }
    setBusy(true);
    confirmCheckout(result.sessionId)
      .then(async () => {
        setMessage("支付成功，会员已开通。");
        await refresh();
      })
      .catch((e) => {
        setError(
          `${describe(e)} 如果银行已经扣款，请稍后刷新页面；系统会通过 Stripe 支付通知自动补发会员。`,
        );
      })
      .finally(() => setBusy(false));
  }, []);

  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    if (open && !node.open) node.showModal();
    else if (!open && node.open) node.close();
  }, [open]);

  async function buy(planId: string) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const order = await startCheckout(planId, newIdempotencyKey());
      if (order.mock) {
        setMockOrder(order.order_id);
        setMessage("这是本地模拟收银台：不会真实扣款，点下面的按钮即可完成一次完整支付流程。");
        return;
      }
      if (order.checkout_url) {
        window.location.assign(order.checkout_url);
        return;
      }
      setError("没有拿到支付页面地址，请重试。");
    } catch (e) {
      setError(describe(e));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  async function payMock() {
    if (!mockOrder || pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const result = await mockPayOrder(mockOrder);
      setMockOrder(null);
      setMessage(
        result.expires_at
          ? `模拟支付成功，会员已开通至 ${until(result.expires_at)}。`
          : "模拟支付成功，会员已开通。",
      );
      await refresh();
    } catch (e) {
      setError(describe(e));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  // 后端尚未升级或返回空时不要炸掉整个页面，退化成「暂不可购买」。
  const plan = status?.plans?.[0];
  const member = Boolean(status?.member);
  const expiry = until(status?.expires_at ?? null);

  return (
    <>
      <button
        type="button"
        className="btn btn--ghost btn--small membership-entry"
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        {member ? "会员已开通" : "开通会员"}
      </button>
      <dialog
        ref={dialog}
        className="account-dialog"
        aria-labelledby="membership-title"
        onCancel={(event) => {
          event.preventDefault();
          setOpen(false);
        }}
        onClose={() => setOpen(false)}
      >
        <header className="account-dialog__head">
          <h2 id="membership-title">开通会员</h2>
          <button
            type="button"
            className="btn btn--quiet btn--small"
            disabled={busy}
            onClick={() => setOpen(false)}
            aria-label="关闭会员窗口"
          >
            关闭
          </button>
        </header>

        <p className="membership-lede">
          视频下载一直免费、不限次数。会员只针对学习总结：免费用户每天 3 次，
          开通后 30 天内不限次数。
        </p>

        {error ? (
          <p role="alert" className="notice notice--error">
            {error}
          </p>
        ) : null}
        {message ? (
          <p role="status" className="account-message">
            {message}
          </p>
        ) : null}

        {member ? (
          <section className="membership-active" aria-label="会员状态">
            <p>
              <strong>会员生效中</strong>
              {expiry ? ` · 有效期至 ${expiry}` : ""}
            </p>
            <p className="field-note">到期后不会自动续费，学习总结自动回到每天 3 次。</p>
          </section>
        ) : null}

        {plan ? (
          <section className="membership-plan" aria-label="可选套餐">
            <div className="membership-plan__head">
              <strong>{plan.label}</strong>
              <span className="membership-plan__price">{plan.price_label}</span>
            </div>
            <p className="field-note">{plan.note}</p>
            <ul className="membership-benefits">
              <li>学习总结不限次数</li>
              <li>字幕与云端转写两条路线都包含</li>
              <li>一次性付款，不自动续费</li>
              <li>视频下载始终免费、不限次数</li>
            </ul>
            <button
              type="button"
              className="btn btn--primary"
              disabled={busy || signedIn === false}
              onClick={() => void buy(plan.id)}
            >
              {busy ? "正在创建订单…" : member ? `再买 ${plan.days} 天` : `开通 ${plan.days} 天`}
            </button>
            {signedIn === false ? (
              <p className="field-note">请先用右上角「登录 / 注册」登录，会员会记在这个账号上。</p>
            ) : null}
          </section>
        ) : null}

        {mockOrder ? (
          <button
            type="button"
            className="btn btn--primary"
            disabled={busy}
            onClick={() => void payMock()}
          >
            {busy ? "正在模拟支付…" : "模拟支付成功"}
          </button>
        ) : null}

        <p className="field-note">
          {status?.mock
            ? "当前是本地模拟模式：没有配置 Stripe 密钥，所以不会真实扣款。"
            : "付款在 Stripe 托管的收银台完成，本站不接触你的卡号。"}
          {status && !status.webhook_configured && !status.mock
            ? " 未配置支付通知密钥时，回跳页面会主动向 Stripe 核对一次订单。"
            : ""}
        </p>
      </dialog>
    </>
  );
}

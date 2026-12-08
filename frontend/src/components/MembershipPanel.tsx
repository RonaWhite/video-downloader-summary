import { useEffect, useRef, useState } from "react";
import {
  confirmAfdianOrder, confirmCheckout, consumeBillingReturn, forgetAfdianOrder,
  getBillingStatus, mockPayOrder, newIdempotencyKey, pendingAfdianOrder,
  rememberAfdianOrder, startCheckout,
} from "../billingApi";
import type { BillingStatus } from "../billingApi";
import { getAuthStatus } from "../authApi";

function describe(error: unknown) {
  return error instanceof Error ? error.message : "操作失败，请重试。";
}

/** Join a provider error and our own hint without doubling the trailing period. */
function withHint(error: unknown, hint: string) {
  return `${describe(error).replace(/[。！？!?.]+$/, "")}。${hint}`;
}

/**
 * Provider errors are written for whoever is setting the project up, not for a
 * buyer. When the channel itself is misconfigured (bad token/signature), say so
 * plainly instead of surfacing the supplier's raw wording to a paying user.
 */
function payError(error: unknown) {
  const message = describe(error);
  if (/爱发电|afdian/i.test(message) && /token|sign|配置|user_id/i.test(message)) {
    return "支付通道暂时不可用，请稍后再试，或者直接联系作者。要是钱已经扣了，联系作者补发会员就行。";
  }
  return withHint(error, "如果钱已经付了，可以稍后再点「我已支付，刷新状态」。");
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
 * Four states share one backend fulfillment path:
 *   mock   — no payment provider configured, a local "pay" button stands in for
 *            the hosted checkout page so the whole flow can be exercised offline.
 *   stripe — a real Checkout Session; we only redirect to Stripe's hosted page,
 *            and Stripe comes back with ?billing=success&session_id=…
 *   afdian — 爱发电's hosted page; it does not support return parameters, so we
 *            remember the order id locally and ask the server to look the order
 *            up after the user comes back.
 *   return — we ask the server to verify the payment before showing success.
 */
export function MembershipPanel() {
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [signedIn, setSignedIn] = useState<boolean | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [mockOrder, setMockOrder] = useState<string | null>(null);
  const [afdianOrder, setAfdianOrder] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef(false);
  const returned = useRef(false);
  const restored = useRef(false);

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
      setMessage("这次没有扣款，想开通随时再来。");
      return;
    }
    if (!result.sessionId) {
      setError("这次没拿到订单号，麻烦重新点一次开通。如果钱已经付了，找客服帮你核对。");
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
          withHint(
            e,
            "如果钱已经扣了，稍等一会儿刷新页面就行，支付平台的通知到了会自动给你开通。",
          ),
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

  /** 主动问服务器：这笔爱发电订单付了没。只回 pending 时不算错误。 */
  async function checkAfdian(orderId: string, quiet = false) {
    if (pending.current) return;
    pending.current = true;
    setChecking(true);
    if (!quiet) setError("");
    try {
      const result = await confirmAfdianOrder(orderId);
      if (result.status === "paid") {
        forgetAfdianOrder();
        setAfdianOrder(null);
        setMessage(
          result.expires_at
            ? `支付成功，会员已开通至 ${until(result.expires_at)}。`
            : "支付成功，会员已开通。",
        );
        await refresh();
      } else if (!quiet) {
        setMessage(
          "还没查到这笔订单的付款记录。爱发电到账可能有延迟，付完等一两分钟再点「我已支付，刷新状态」。",
        );
      }
    } catch (e) {
      // 这个订单号在服务端根本不存在（换过数据目录、清过库），本地记录就是
      // 垃圾数据：直接丢掉，别让「我已支付」按钮一直挂在面板里。
      if (/订单不存在/.test(describe(e))) {
        forgetAfdianOrder();
        setAfdianOrder(null);
      }
      if (!quiet) setError(payError(e));
    } finally {
      pending.current = false;
      setChecking(false);
    }
  }

  // 爱发电跳回来是整页加载，内存状态全丢；靠本地记录找回订单再静默查一次。
  // 关键：只有查到「已付款」才主动弹窗。没付款的单子只在本地留个记录，
  // 用户自己点开「开通会员」时才会看到「我已支付，刷新状态」，避免每次刷新
  // 都被一个没付款的旧订单挡住视线。
  // 注意：不能复用 returned ref——Stripe 回跳的 effect 已经无条件把它置 true 了。
  useEffect(() => {
    if (restored.current) return;
    restored.current = true;
    const orderId = pendingAfdianOrder();
    if (!orderId) return;
    setAfdianOrder(orderId);
    void confirmAfdianOrder(orderId)
      .then(async (result) => {
        if (result.status !== "paid") return;
        forgetAfdianOrder();
        setAfdianOrder(null);
        setMessage(
          result.expires_at
            ? `支付成功，会员已开通至 ${until(result.expires_at)}。`
            : "支付成功，会员已开通。",
        );
        setOpen(true);
        await refresh();
      })
      .catch((e) => {
        // 服务端已经没有这笔单（换过数据目录、清过库），本地记录作废。
        if (/订单不存在/.test(describe(e))) {
          forgetAfdianOrder();
          setAfdianOrder(null);
        }
        /* 其余网络或配置问题静默失败，用户可手动打开面板重试。 */
      });
  }, []);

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
        setMessage("这是本地演示收银台：不会真实扣款，点下面的按钮即可走完一次完整支付流程。");
        return;
      }
      if (order.mode === "afdian" && order.checkout_url) {
        rememberAfdianOrder(order.order_id);
        setAfdianOrder(order.order_id);
        window.location.assign(order.checkout_url);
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
          ? `演示支付成功，会员已开通至 ${until(result.expires_at)}。`
          : "演示支付成功，会员已开通。",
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
              <p className="field-note">会员是绑在账号上的，先点右上角「登录 / 注册」，登录完再回来开通就行。</p>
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
            {busy ? "正在完成演示支付…" : "完成演示支付"}
          </button>
        ) : null}

        {afdianOrder ? (
          <button
            type="button"
            className="btn btn--primary"
            disabled={checking}
            onClick={() => void checkAfdian(afdianOrder)}
          >
            {checking ? "正在查询付款记录…" : "我已支付，刷新状态"}
          </button>
        ) : null}

        <p className="field-note">
          {status?.provider === "afdian"
            ? "付款在爱发电完成，可用微信或支付宝；本站不接触你的支付账号。回到本页后会自动核对是否到账。"
            : status?.mock
              ? "当前是本地演示模式：没有配置支付通道，所以不会真实扣款。"
              : "付款在 Stripe 托管的收银台完成，本站不接触你的卡号。"}
        </p>
      </dialog>
    </>
  );
}

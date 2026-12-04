import { request } from "./api";

export interface BillingPlan {
  id: string;
  label: string;
  days: number;
  amount: number;
  currency: string;
  price: string;
  price_label: string;
  note: string;
}

export interface BillingStatus {
  mock: boolean;
  provider: "afdian" | "stripe" | "mock" | string;
  currency: string;
  plans: BillingPlan[];
  member: boolean;
  expires_at: string | null;
  plan_id: string | null;
  webhook_configured: boolean;
}

export interface CheckoutResult {
  order_id: string;
  mode: string;
  amount: number;
  currency: string;
  mock?: boolean;
  checkout_url?: string | null;
}

export interface PayResult {
  order_id: string;
  member: boolean;
  expires_at: string | null;
}

function post<T>(path: string, body?: object): Promise<T> {
  return request<T>(`/api/billing/${path}`, {
    method: "POST",
    body: JSON.stringify(body ?? {}),
  });
}

export const getBillingStatus = () =>
  request<BillingStatus>("/api/billing/status", { cache: "no-store" });

/** Idempotency key is generated once per click, so a retried request cannot create a second order. */
export function newIdempotencyKey(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export const startCheckout = (planId: string, idempotencyKey: string) =>
  post<CheckoutResult>("checkout", { plan_id: planId, idempotency_key: idempotencyKey });

export const mockPayOrder = (orderId: string) =>
  post<PayResult>(`orders/${encodeURIComponent(orderId)}/mock-pay`);

export const confirmCheckout = (sessionId: string) =>
  post<PayResult>("confirm", { session_id: sessionId });

export interface AfdianConfirmResult {
  order_id: string;
  status: "paid" | "pending";
  member: boolean;
  expires_at: string | null;
}

/**
 * 爱发电不会带参数跳回本站，所以由用户回到页面后主动问一次「付了没」。
 * 未付款时后端只回 pending，不报错。
 */
export const confirmAfdianOrder = (orderId: string) =>
  post<AfdianConfirmResult>(`orders/${encodeURIComponent(orderId)}/confirm-afdian`);

/**
 * 跳去爱发电再回来是一次整页加载，内存里的订单号会丢，所以先落到
 * localStorage；确认到账后立刻清掉，避免下次误提示。超过 2 小时的残留
 * 记录直接忽略，免得没付款的旧单一直弹窗。
 */
const AFDIAN_PENDING_KEY = "clipsave.afdian.pending-order";
const AFDIAN_PENDING_TTL = 2 * 60 * 60 * 1000;

export function rememberAfdianOrder(orderId: string): void {
  try {
    window.localStorage.setItem(
      AFDIAN_PENDING_KEY,
      JSON.stringify({ id: orderId, ts: Date.now() }),
    );
  } catch {
    /* 隐私模式禁用存储时忽略：用户仍可手动刷新重试。 */
  }
}

export function forgetAfdianOrder(): void {
  try {
    window.localStorage.removeItem(AFDIAN_PENDING_KEY);
  } catch {
    /* 同上。 */
  }
}

export function pendingAfdianOrder(): string | null {
  try {
    const raw = window.localStorage.getItem(AFDIAN_PENDING_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw) as { id?: string; ts?: number };
    if (!saved?.id || !saved.ts || Date.now() - saved.ts > AFDIAN_PENDING_TTL) {
      window.localStorage.removeItem(AFDIAN_PENDING_KEY);
      return null;
    }
    return saved.id;
  } catch {
    return null;
  }
}

/** Read the Stripe return parameters once and strip them from the address bar. */
export function consumeBillingReturn(): { state: "success" | "cancel"; sessionId: string } | null {
  const url = new URL(window.location.href);
  const state = url.searchParams.get("billing");
  if (state !== "success" && state !== "cancel") return null;
  const sessionId = url.searchParams.get("session_id") || "";
  url.searchParams.delete("billing");
  url.searchParams.delete("session_id");
  window.history.replaceState(null, "", url.href);
  return { state, sessionId };
}

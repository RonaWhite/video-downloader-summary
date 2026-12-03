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

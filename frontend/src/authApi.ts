import { request } from "./api";

export interface AccountUser {
  id: string;
  email: string;
  email_verified: boolean;
}
export interface AuthStatus {
  user: AccountUser | null;
  development_mode: boolean;
}
export interface DevMail {
  id: string;
  kind: "verify" | "reset" | "verification" | "password_reset";
  email: string;
  token: string;
  link: string;
  created_at: string;
  expires_at: string;
}
export interface DevMailbox {
  items: DevMail[];
  development_mode: boolean;
}
function post<T>(path: string, body?: object): Promise<T> {
  return request<T>(`/api/auth/${path}`, {
    method: "POST",
    body: JSON.stringify(body ?? {}),
  });
}
export const getAuthStatus = () => request<AuthStatus>("/api/auth/status", { cache: "no-store" });
export const registerAccount = (email: string, password: string) => post<AuthStatus>("register", { email, password });
export const loginAccount = (email: string, password: string) => post<AuthStatus>("login", { email, password });
export const logoutAccount = () => post<{ ok: boolean }>("logout");
export const requestVerification = () => post<{ ok: boolean; message: string; development_mode: boolean }>("verification/request");
export const confirmVerification = (token: string) => post<{ ok: boolean }>("verification/confirm", { token });
export const requestPasswordReset = (email: string) => post<{ ok: boolean; message: string; development_mode: boolean }>("password/request", { email });
export const resetPassword = (token: string, password: string) => post<{ ok: boolean }>("password/reset", { token, password });
export const getDevMailbox = () => request<DevMailbox>("/api/auth/dev-mailbox", { cache: "no-store" });

/** Drop account-specific note selection and all in-memory caches/SSE by a full navigation. */
export function identityReloadTarget(href: string): string {
  const url = new URL(href);
  url.searchParams.delete("auth_action");
  url.searchParams.delete("token");
  if (url.hash.startsWith("#learn/")) url.hash = "learn";
  return url.href;
}

/** Consume test-mail links once; tokens must not remain in the address bar/referrer. */
export function consumeAuthLink(): { action: "verify" | "reset"; token: string } | null {
  const url = new URL(window.location.href);
  const action = url.searchParams.get("auth_action");
  const token = url.searchParams.get("token");
  if (action !== "verify" && action !== "reset") return null;
  url.searchParams.delete("auth_action");
  url.searchParams.delete("token");
  window.history.replaceState(null, "", url.href);
  return token ? { action, token } : null;
}
export function reloadIdentity() {
  window.history.replaceState(null, "", identityReloadTarget(window.location.href));
  window.location.reload();
}

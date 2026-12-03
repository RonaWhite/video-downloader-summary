import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import {
  confirmVerification, consumeAuthLink, getAuthStatus, getDevMailbox, identityReloadTarget,
  loginAccount, logoutAccount, registerAccount, reloadIdentity,
  requestPasswordReset, requestVerification, resetPassword,
} from "./authApi";

afterEach(() => { vi.unstubAllGlobals(); });
function mockFetch(payload: unknown = { ok: true }, status = 200) {
  const fetcher = vi.fn().mockImplementation(async () => new Response(JSON.stringify(payload), { status }));
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

describe("account API contract", () => {
  it("sends all mutations as same-origin JSON POSTs without browser persistence", async () => {
    const fetcher = mockFetch();
    const storage = { setItem: vi.fn(), getItem: vi.fn() };
    vi.stubGlobal("localStorage", storage);
    await registerAccount("reader@example.test", "secret-123");
    await loginAccount("reader@example.test", "secret-123");
    await logoutAccount();
    await requestVerification();
    await confirmVerification("verify-token");
    await requestPasswordReset("reader@example.test");
    await resetPassword("reset-token", "new-secret-123");
    expect(fetcher.mock.calls.map(([path, init]) => [path, init])).toEqual([
      ["/api/auth/register", expect.objectContaining({ body: JSON.stringify({ email: "reader@example.test", password: "secret-123" }) })],
      ["/api/auth/login", expect.objectContaining({ body: JSON.stringify({ email: "reader@example.test", password: "secret-123" }) })],
      ["/api/auth/logout", expect.objectContaining({ body: "{}" })],
      ["/api/auth/verification/request", expect.objectContaining({ body: "{}" })],
      ["/api/auth/verification/confirm", expect.objectContaining({ body: JSON.stringify({ token: "verify-token" }) })],
      ["/api/auth/password/request", expect.objectContaining({ body: JSON.stringify({ email: "reader@example.test" }) })],
      ["/api/auth/password/reset", expect.objectContaining({ body: JSON.stringify({ token: "reset-token", password: "new-secret-123" }) })],
    ]);
    for (const [, init] of fetcher.mock.calls) {
      expect(init.method).toBe("POST");
      expect(init.credentials).toBe("same-origin");
      expect(init.headers).toEqual({ "Content-Type": "application/json" });
    }
    expect(storage.setItem).not.toHaveBeenCalled();
    expect(storage.getItem).not.toHaveBeenCalled();
  });
  it("reads only cookie-scoped status/mailbox with no cached response or email query", async () => {
    const fetcher = mockFetch();
    await getAuthStatus(); await getDevMailbox();
    expect(fetcher.mock.calls.map(([path]) => path)).toEqual(["/api/auth/status", "/api/auth/dev-mailbox"]);
    for (const [, init] of fetcher.mock.calls) expect(init).toMatchObject({ cache: "no-store", credentials: "same-origin" });
  });
  it("preserves backend error messages, including anonymous active-work conflicts", async () => {
    mockFetch({ error: { code: "auth_tasks_active", message: "请等待匿名任务完成", retryable: false } }, 409);
    await expect(loginAccount("a@b.test", "password")).rejects.toMatchObject({
      code: "auth_tasks_active", message: "请等待匿名任务完成", status: 409,
    } satisfies Partial<ApiError>);
  });
});

describe("identity and link isolation", () => {
  it("clears note selection and sensitive query while preserving the learn view", () => {
    expect(identityReloadTarget("http://localhost/?auth_action=reset&token=secret&other=1#learn/old-id"))
      .toBe("http://localhost/?other=1#learn");
    expect(identityReloadTarget("http://localhost/#workbench")).toBe("http://localhost/#workbench");
  });
  it("uses a full reload after synchronously removing the old note selection", () => {
    const replaceState = vi.fn(), reload = vi.fn();
    vi.stubGlobal("window", { history: { replaceState }, location: { href: "http://localhost/#learn/private-id", reload } });
    reloadIdentity();
    expect(replaceState).toHaveBeenCalledWith(null, "", "http://localhost/#learn");
    expect(reload).toHaveBeenCalledOnce();
    expect(replaceState.mock.invocationCallOrder[0]).toBeLessThan(reload.mock.invocationCallOrder[0]);
  });
  it("consumes test link token from the address bar without storing credentials", () => {
    const replaceState = vi.fn();
    vi.stubGlobal("window", { history: { replaceState }, location: { href: "http://localhost/?auth_action=verify&token=one-time#learn" } });
    expect(consumeAuthLink()).toEqual({ action: "verify", token: "one-time" });
    expect(replaceState).toHaveBeenCalledWith(null, "", "http://localhost/#learn");
  });
});

/** Isolated mocked account UI regression; no backend, build, real mail or paid API calls. */
import assert from "node:assert/strict";
import { createServer } from "vite";
import { chromium } from "playwright-core";

const server = await createServer({ server: { host: "127.0.0.1", port: 0, strictPort: false } });
let browser;
try {
  await server.listen();
  const address = server.httpServer.address();
  const base = `http://127.0.0.1:${address.port}`;
  browser = await chromium.launch({ channel: "chrome", headless: true });
  const context = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const page = await context.newPage();
  const failures = [];
  page.on("pageerror", (error) => failures.push(error.message));
  let authenticated = false;
  const calls = [];
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    calls.push({ path, method: request.method(), body: request.postData() });
    const user = authenticated ? { id: "user-test", email: "reader@example.test", email_verified: false } : null;
    let body = {};
    if (path === "/api/auth/status") body = { user, development_mode: true };
    else if (path === "/api/auth/login") { authenticated = true; body = { user: { id: "user-test", email: "reader@example.test", email_verified: false }, development_mode: true }; }
    else if (path === "/api/auth/logout") { authenticated = false; body = { ok: true }; }
    else if (path === "/api/auth/dev-mailbox") body = { items: [{ id: "mail-test", kind: "password_reset", email: "reader@example.test", token: "test-token", created_at: "2026-12-01", expires_at: "2099-01-01T00:00:00Z", link: "/?auth_action=reset&token=test-token" }], development_mode: true };
    else if (path === "/api/auth/password/request") body = { ok: true, message: "已生成开发测试记录，不发送真实邮件。", development_mode: true };
    else if (path === "/api/jobs" || path === "/api/platforms" || path === "/api/summaries") body = { items: [], next_cursor: null }; 
    else if (path.startsWith("/api/summaries/")) return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "测试记录不存在", retryable: false } } });
    else if (path === "/api/events") return route.fulfill({ status: 200, contentType: "text/event-stream", body: "" });
    else if (path === "/api/health") return route.fulfill({ status: 503, json: { error: { message: "测试环境", code: "test", retryable: false } } });
    await route.fulfill({ status: 200, json: body });
  });
  await page.goto(`${base}/#learn/old-private-id`);
  const entry = page.getByRole("button", { name: "登录 / 注册" });
  await entry.click();
  const dialog = page.getByRole("dialog");
  await dialog.waitFor({ state: "visible" });
  assert.match(await dialog.innerText(), /本地开发测试/);
  assert.equal(await page.locator("#account-password").getAttribute("autocomplete"), "current-password");
  await page.keyboard.press("Escape");
  await dialog.waitFor({ state: "hidden" });
  assert.equal(await entry.evaluate((node) => node === document.activeElement), true, "Escape restores opener focus");
  await entry.click();
  await page.getByRole("button", { name: "创建账号", exact: true }).click();
  assert.equal(await page.getByLabel("密码", { exact: true }).getAttribute("minlength"), "10");
  assert.equal(await page.getByLabel("密码", { exact: true }).getAttribute("autocomplete"), "new-password");
  await page.getByRole("button", { name: "返回登录", exact: true }).click();
  await page.getByLabel("邮箱", { exact: true }).fill("reader@example.test");
  await page.getByLabel("密码", { exact: true }).fill("test-password-123");
  await page.getByRole("button", { name: "登录账号", exact: true }).click();
  await page.getByRole("button", { name: "我的账号", exact: true }).waitFor();
  assert.equal(new URL(page.url()).hash, "#learn", "identity switch removes selected private note");
  assert.equal(await page.evaluate(() => localStorage.length), 0, "credentials never persisted");
  await page.getByRole("button", { name: "我的账号", exact: true }).click();
  assert.match(await dialog.innerText(), /reader@example.test/);
  await page.getByRole("button", { name: "退出登录", exact: true }).click();
  await entry.waitFor();
  await entry.click();
  await page.getByRole("button", { name: "忘记密码", exact: true }).click();
  await page.getByLabel("邮箱", { exact: true }).fill("reader@example.test");
  await page.getByRole("button", { name: "生成测试重置邮件", exact: true }).click();
  await page.getByRole("button", { name: "重置此账号密码", exact: true }).waitFor();
  assert.match(await dialog.innerText(), /仅显示当前浏览器关联/);
  await page.getByRole("button", { name: "重置此账号密码", exact: true }).click();
  assert.equal(await page.getByLabel("新密码", { exact: true }).getAttribute("autocomplete"), "new-password");
  const overflow = await dialog.evaluate((node) => node.scrollWidth > node.clientWidth || node.getBoundingClientRect().right > innerWidth);
  assert.equal(overflow, false, "375px account modal must not overflow");
  await page.getByRole("button", { name: "关闭账号窗口" }).click();
  await dialog.waitFor({ state: "hidden" });
  assert.equal(calls.some((call) => call.path.includes("dev-mailbox?") || call.path.includes("reader@")), false);
  assert.deepEqual(failures, []);
  console.log("PASS auth UI: 375px layout, native Escape/focus restore, close, labels/autocomplete, registration limits, login/logout reload and note-id reset, no credential persistence, cookie-only test mailbox/password reset selection; no page errors.");
  await context.close();
} finally {
  await browser?.close();
  await server.close();
}

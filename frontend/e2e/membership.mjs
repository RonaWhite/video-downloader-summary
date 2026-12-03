/** 会员购买真实浏览器验收（本地模拟收银台，不联网、不扣款）。 */
import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const BASE = process.env.CLIPSAVE_BASE || "http://127.0.0.1:8795";
const SHOTS = "E:/Codex产物/会员验收";

const browser = await chromium.launch({ channel: "msedge", headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
const page = await context.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));

try {
  await page.goto(BASE, { waitUntil: "networkidle" });
  const entry = page.getByRole("button", { name: "登录 / 注册" });
  await entry.waitFor({ timeout: 15000 });

  // 注册 + 验证
  await entry.click();
  const account = page.getByRole("dialog");
  await account.waitFor({ state: "visible" });
  await page.getByRole("button", { name: "创建账号", exact: true }).click();
  const email = `browser-${Date.now()}@example.com`;
  await page.getByLabel("邮箱", { exact: true }).fill(email);
  await page.getByLabel("密码", { exact: true }).fill("browser-pass-123");
  await page.getByRole("button", { name: "注册账号", exact: true }).click();
  await page.getByRole("button", { name: "我的账号", exact: true }).waitFor({ timeout: 15000 });
  await page.getByRole("button", { name: "我的账号", exact: true }).click();
  // 注册不会自动发信，先在本浏览器生成一封测试验证邮件。
  await page.getByRole("button", { name: "生成测试验证邮件" }).click();
  await page.getByRole("button", { name: "验证此邮箱" }).first().click({ timeout: 30000 });
  await page.getByRole("button", { name: "验证邮箱", exact: true }).click();
  await page.waitForTimeout(600);
  await page.getByRole("button", { name: "关闭账号窗口" }).click();
  await account.waitFor({ state: "hidden" });

  // 打开会员窗口
  const memberEntry = page.getByRole("button", { name: "开通会员" });
  await memberEntry.click();
  const dialog = page.getByRole("dialog");
  await dialog.waitFor({ state: "visible" });
  const text = await dialog.innerText();
  assert.match(text, /视频下载一直免费、不限次数/);
  assert.match(text, /USD 5\.00/);
  assert.match(text, /30 天内不限次数/);
  await page.screenshot({ path: `${SHOTS}/01-membership-dialog.png` });

  // 创建订单 → 模拟收银台
  await dialog.getByRole("button", { name: /开通 30 天/ }).click();
  await page.getByRole("button", { name: "模拟支付成功" }).waitFor({ timeout: 15000 });
  assert.match(await dialog.innerText(), /本地模拟收银台/);
  await page.screenshot({ path: `${SHOTS}/02-mock-checkout.png` });

  await page.getByRole("button", { name: "模拟支付成功" }).click();
  await page.waitForTimeout(1200);
  const after = await dialog.innerText();
  assert.match(after, /会员生效中/, `未显示会员生效：${after.slice(0, 200)}`);
  assert.match(after, /有效期至/);
  await page.screenshot({ path: `${SHOTS}/03-membership-active.png` });

  await page.getByRole("button", { name: "关闭会员窗口" }).click();
  await dialog.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "会员已开通" }).waitFor({ timeout: 10000 });

  // 取消回跳也要能正常提示
  await page.goto(`${BASE}/?billing=cancel`, { waitUntil: "networkidle" });
  const cancelDialog = page.getByRole("dialog");
  await cancelDialog.waitFor({ state: "visible", timeout: 15000 });
  assert.match(await cancelDialog.innerText(), /已取消支付/);
  assert.equal(new URL(page.url()).search, "", "回跳参数必须从地址栏清掉");

  const overflow = await cancelDialog.evaluate(
    (node) => node.scrollWidth > node.clientWidth + 1,
  );
  assert.equal(overflow, false, "对话框不应横向溢出");

  // 375px 窄屏
  await page.setViewportSize({ width: 375, height: 812 });
  await page.waitForTimeout(300);
  const mobileOverflow = await cancelDialog.evaluate(
    (node) => node.getBoundingClientRect().right > innerWidth + 1,
  );
  assert.equal(mobileOverflow, false, "375px 下对话框不应超出屏幕");
  await page.screenshot({ path: `${SHOTS}/04-membership-375.png` });

  assert.deepEqual(errors, [], `页面脚本错误：${errors.join("; ")}`);
  console.log(
    JSON.stringify({
      flow: "register/verify/open-membership/mock-pay/active/cancel-return",
      email,
      dialogOverflow: overflow,
      mobileOverflow,
      pageerrors: errors.length,
    }),
  );
} finally {
  await context.close();
  await browser.close();
}

/**
 * 视频坞界面的浏览器验收脚本。
 *
 * 前置：后端已在本机运行（默认 http://127.0.0.1:8765）且已挂载 frontend/dist。
 * 运行：npm run e2e
 *
 * 依赖本机 Google Chrome（playwright-core 不下载浏览器，使用 channel: "chrome"）。
 */
import { mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright-core";

const BASE = process.env.CLIPSAVE_BASE ?? "http://127.0.0.1:8765";
const SHOT_DIR = process.env.CLIPSAVE_SHOT_DIR ?? "E:/Codex产物/视频下载与总结器/reports/screenshots/download";
const VIEWPORTS = [
  { name: "desktop-1440", width: 1440, height: 900 },
  { name: "laptop-1024", width: 1024, height: 800 },
  { name: "tablet-768", width: 768, height: 900 },
  { name: "mobile-375", width: 375, height: 812 },
];

const failures = [];

function check(label, ok, detail = "") {
  console.log(`${ok ? "PASS" : "FAIL"}  ${label}${detail ? `  ${detail}` : ""}`);
  if (!ok) failures.push(label);
}

async function settle(page) {
  await page.goto(BASE, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".engine-chip.is-ok", { timeout: 20_000 });
  await page.waitForSelector(".platform-pill", { timeout: 10_000 });
}

async function inspectLayout(browser, viewport) {
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
    deviceScaleFactor: 1,
  });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(String(error)));

  await settle(page);
  await page.waitForTimeout(300);

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  const smallTargets = await page.evaluate(() =>
    Array.from(document.querySelectorAll("button, a.btn"))
      .filter((node) => node.getBoundingClientRect().height > 0)
      .map((node) => ({
        text: (node.textContent ?? "").trim().slice(0, 24),
        height: Math.round(node.getBoundingClientRect().height),
      }))
      .filter((item) => item.height < 44),
  );
  const pills = await page.locator(".platform-pill").count();
  const brandBox = await page.locator(".brand").boundingBox();

  mkdirSync(SHOT_DIR, { recursive: true });
  await page.screenshot({
    path: resolve(SHOT_DIR, `e2e-${viewport.name}.png`),
    fullPage: true,
  });

  check(`${viewport.name} 无横向溢出`, overflow <= 0, `scrollWidth-innerWidth=${overflow}`);
  check(`${viewport.name} 触控目标 ≥ 44px`, smallTargets.length === 0, JSON.stringify(smallTargets));
  check(`${viewport.name} 平台标签为 4 个`, pills === 4, `count=${pills}`);
  check(`${viewport.name} 品牌区可见`, Boolean(brandBox && brandBox.width > 0));
  check(`${viewport.name} 控制台无错误`, errors.length === 0, errors.join(" | "));

  await context.close();
}

async function inspectInteractions(browser) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const errors = [];
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("Failed to load resource")) {
      errors.push(message.text());
    }
  });
  await settle(page);

  // 账号面板的对话框也含 submit 按钮，这里必须限定在解析表单内。
  const submit = page.locator(".parser button[type=\"submit\"]");
  const input = page.locator("#video-url");

  // 1. 空提交给出明确提示
  await submit.click();
  await page.waitForSelector(".parser__error", { timeout: 5000 });
  check(
    "空提交提示",
    (await page.locator(".parser__error").innerText()).includes("先粘贴一个视频链接"),
  );

  // 2. 未识别域名提示
  await input.fill("https://example.com/watch?v=1");
  await page.waitForSelector(".field-hint.is-warn", { timeout: 5000 });
  check(
    "未识别域名提示",
    (await page.locator(".field-hint.is-warn").innerText()).includes("暂未识别该域名"),
  );

  // 3. 识别哔哩哔哩
  await input.fill("https://www.bilibili.com/video/BV1xx411c7mD");
  await page.waitForSelector(".field-hint.is-detected", { timeout: 5000 });
  check(
    "识别哔哩哔哩",
    (await page.locator(".field-hint.is-detected").innerText()).includes("识别到 哔哩哔哩"),
  );

  // 4. 键盘 Tab 从输入框落到提交按钮
  await input.focus();
  await page.keyboard.press("Tab");
  const focusedText = await page.evaluate(() => (document.activeElement?.textContent ?? "").trim());
  check("Tab 焦点落到解析按钮", focusedText.includes("解析链接"), focusedText);

  // 5. 健康检查面板可展开并显示限额
  await page.locator(".engine-chip").click();
  await page.waitForSelector("#health-panel", { timeout: 5000 });
  const limits = await page.locator(".health__limits").innerText();
  check("健康面板限额文案", limits.includes("单任务") && limits.includes("文件保留"), limits);

  await page.screenshot({
    path: resolve(SHOT_DIR, "e2e-interaction-desktop-1440.png"),
    fullPage: true,
  });
  check("交互过程无控制台错误", errors.length === 0, errors.join(" | "));
  await context.close();
}

async function main() {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    for (const viewport of VIEWPORTS) {
      await inspectLayout(browser, viewport);
    }
    await inspectInteractions(browser);
  } finally {
    await browser.close();
  }
  if (failures.length > 0) {
    console.error(`\n${failures.length} 项未通过：${failures.join("；")}`);
    process.exitCode = 1;
    return;
  }
  console.log("\n全部验收项通过。");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});

/** Real application UI acceptance; uses the explicitly labelled validation session. */
import { readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";

const root = "E:/Codex产物/视频下载与总结器";
const state = JSON.parse(
  readFileSync(`${root}/work/validation-state.json`, "utf8"),
);
const report = [];
const label = process.env.CLIPSAVE_LEARNING_KIND ?? "learning";
const dir = `${root}/reports/screenshots/${label}`;
mkdirSync(dir, { recursive: true });
function check(name, ok, detail = "") {
  report.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"} ${name} ${detail}`);
}
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const width of [375, 768, 1024, 1440]) {
    const context = await browser.newContext({
      viewport: { width, height: 1000 },
    });
    await context.addCookies([
      {
        name: "clipsave_sid",
        value: state.session_id,
        url: state.base,
        httpOnly: true,
        sameSite: "Lax",
      },
    ]);
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(`${state.base}/#learn/${(process.env.CLIPSAVE_LEARNING_ID ?? state.summary_id)}`);
    await page.locator(".note-header h2").waitFor({ timeout: 20000 });
    check(
      `${width}px 无横向溢出`,
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    check(
      `${width}px 三个内容视图`,
      (await page.getByRole("tab").count()) === 3,
    );
    check(
      `${width}px 去除固定额度`,
      !(await page.locator("body").innerText()).includes("剩 3 次"),
    );
    await page.getByRole("tab", { name: "转录原文", exact: true }).click();
    await page.screenshot({
      path: `${dir}/${width}-transcript.png`,
      fullPage: true,
    });
    // 转录原文是异步拉取的，先等首行出现再统计，避免截图耗时波动造成假失败。
    await page
      .locator(".transcript-line")
      .first()
      .waitFor({ timeout: 15000 })
      .catch(() => {});
    const lines = await page.locator(".transcript-line").count();
    check(`${width}px 转录已显示`, lines > 0, `sentences=${lines}`);
    if (lines) {
      const text = await page
        .locator(".transcript-line span")
        .first()
        .innerText();
      await page.getByLabel("搜索全部原文").fill(text.slice(0, 3));
      await page.waitForTimeout(650);
      check(
        `${width}px 原文搜索`,
        (await page.locator(".transcript-line").count()) > 0,
      );
      await page.getByLabel("搜索全部原文").fill("");
    }
    await page.getByRole("tab", { name: "学习笔记", exact: true }).click();
    if (await page.locator(".note-sources button").count()) {
      await page.getByRole("button", { name: "查看原文依据", exact: true }).last().click();
      await page
        .locator(".transcript-line.is-focused")
        .waitFor({ timeout: 10000 });
      check(`${width}px 知识回查定位`, true);
    }
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: `${dir}/${width}-overview.png`,
      fullPage: true,
    });
    check(
      `${width}px 无浏览器脚本错误`,
      errors.length === 0,
      errors.join(" | "),
    );
    await context.close();
  }
} finally {
  await browser.close();
}
writeFileSync(
  `${root}/reports/${label}-e2e.json`,
  JSON.stringify(report, null, 2),
);
if (report.some((r) => !r.ok)) process.exitCode = 1;

/** Offline UI regression: route-specific consent; no AI requests or user history changes. */
import { mkdirSync } from "node:fs";
import { chromium } from "playwright-core";

const base = process.env.CLIPSAVE_BASE ?? "http://127.0.0.1:8766";
const output = process.env.CLIPSAVE_SHOT_DIR ?? "E:/Codex产物/视频下载与总结器/字幕优先/outputs";
const channel = process.env.CLIPSAVE_CHANNEL ?? "chrome";
mkdirSync(output, { recursive: true });
const browser = await chromium.launch({ channel, headless: true });
try {
  for (const kind of ["subtitle", "asr"]) {
    for (const width of [390, 1440]) {
      const context = await browser.newContext({ viewport: { width, height: 950 } });
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", e => errors.push(e.message));
      let paidCalls = 0;
      await page.route("**/api/**", async route => {
        const path = new URL(route.request().url()).pathname;
        let body;
        if (path === "/api/ai/status") body = { configured: true, alignment_ready: false, model: "test-model", budget_yuan: 5, detail: "未安装本机对齐模型" };
        else if (path === "/api/jobs") body = { items: [{ id: "fixture", analysis_id: "fixture", platform: "bilibili", title: "字幕优先验收样本（离线）", status: "succeeded", option: { id: "v720", kind: "video", label: "720P", ext: "mp4" }, artifact: { id: "artifact", filename: "sample.mp4", size: 1024, mime: "video/mp4", duration_seconds: 60, download_url: "/fixture", expires_at: "2099-01-01T00:00:00Z" } }] };
        else if (path === "/api/summaries") {
          if (route.request().method() === "POST") paidCalls++;
          body = { items: [], next_cursor: null };
        } else if (path === "/api/summaries/fixture") {
          body = { id: "fixture", artifact_id: "artifact", title: "字幕优先验收样本（离线）", duration_seconds: 60,
            elapsed_seconds: 2, model: "test-model", status: "succeeded", progress: {}, usage: {},
            transcript_source: { kind, label: kind === "subtitle" ? "平台自动字幕" : "云端转写 · WhisperX 音频对齐", language: "ai-zh" },
            result: { overview: "通过练习和反馈检查理解。", chapters: [{ title: "学习", summary: "反馈", source_segment_ids: ["sub-0"], start_seconds: 1.25, end_seconds: 59.5 }], knowledge_points: [], limitations: [] },
            media_available: false, video_available: false, media: { retained: false, kind: "missing", audio_available: false, video_available: false, candidates: [], codecs: [], compatibility: { status: "idle", percent: 0 } } };
        } else if (path === "/api/summaries/fixture/transcript") {
          body = { items: [{ id: "sub-0", text: "通过练习和反馈检查理解。", start_seconds: 1.25, end_seconds: 59.5, alignment: "aligned", coverage: 1 }], total: 1, next_offset: null };
        } else if (path === "/api/summary-previews") body = { preview_id: "preview", artifact_id: "artifact", title: "字幕优先验收样本（离线）", duration_seconds: 60, estimated_asr_yuan: kind === "subtitle" ? 0 : .013, budget_yuan: 5, requires_alignment: kind !== "subtitle", transcript_source: { kind, label: kind === "subtitle" ? "平台自动字幕" : "云端转写 · WhisperX 音频对齐", language: "ai-zh", subtitle_type: "automatic" } };
        else if (path === "/api/platforms") body = { items: [{ id: "bilibili", label: "哔哩哔哩", hint: "", hosts: ["bilibili.com"] }] };
        else if (path === "/api/health") body = { status: "ok", checks: [], limits: { max_bytes: 1073741824, queue_limit: 20, download_concurrency: 2, analyze_concurrency: 2, retention_hours: 24 } };
        else if (path === "/api/events") return route.fulfill({ contentType: "text/event-stream", body: ": fixture\n\n" });
        else body = {};
        await route.fulfill({ json: body });
      });
      await page.goto(base);
      await page.getByRole("button", { name: "生成学习总结", exact: true }).click();
      const modal = page.getByRole("dialog");
      await modal.waitFor();
      const button = modal.getByRole("button", { name: "同意云端处理并开始" });
      if ((await button.isEnabled()) !== (kind === "subtitle")) throw Error(`${kind}: incorrect readiness gate`);
      const text = await modal.innerText();
      if (kind === "subtitle" && (!text.includes("无需语音识别") || !text.includes("平台自动字幕"))) throw Error("missing subtitle consent/source");
      if (text.includes("费用估算") || text.includes("¥")) throw Error("confirmed dialog must not show fee estimates");
      if (kind === "asr" && !text.includes("未安装本机对齐模型")) throw Error("missing alignment warning");
      if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw Error("horizontal overflow");
      if (errors.length || paidCalls) throw Error("unexpected script error or summary submission");
      await page.screenshot({ path: `${output}/consent-${kind}-${width}.png`, fullPage: true });
      console.log(`PASS ${kind} ${width}px: consent, source, readiness, layout; no fee text; paid calls=0`);
      await modal.getByRole("button", { name: "返回", exact: true }).click();
      await page.goto(`${base}/#learn/fixture`);
      await page.getByRole("tab", { name: "转录原文", exact: true }).click();
      await page.locator(".transcript-line").waitFor();
      const expected = kind === "subtitle" ? "定位来自平台字幕" : "定位来自音频对齐";
      if (!(await page.locator("body").innerText()).includes(expected)) throw Error("incorrect transcript provenance");
      await page.screenshot({ path: `${output}/transcript-${kind}-${width}.png`, fullPage: true });
      if (errors.length || paidCalls) throw Error("unexpected script error or paid call");
      console.log(`PASS ${kind} ${width}px: learning transcript provenance; paid calls=0`);
      await context.close();
    }
  }
} finally {
  await browser.close();
}

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";
import {
  ApiError,
  cancelJob,
  createAnalysis,
  createJob,
  deleteJob,
  getAnalysis,
  getHealth,
  getPlatforms,
  listJobs,
  retryJob,
} from "./api";
import type { Analysis, Health, Job, Platform } from "./api";
import { AnalysisCard } from "./components/AnalysisCard";
import { AccountPanel } from "./components/AccountPanel";
import { JobsPanel } from "./components/JobsPanel";
import { LearningDesk } from "./components/LearningDesk";
import {
  aiStatus,
  listSummaries,
  previewSummary,
  startSummary,
} from "./summaryApi";
import type { AIStatus, Preview } from "./summaryApi";
import { detectPlatform, formatBytes, platformLabel } from "./format";
import {
  AlertIcon,
  ArrowRightIcon,
  BrandMark,
  CheckIcon,
  ChevronDownIcon,
  LinkIcon,
  ShieldIcon,
} from "./icons";

const PLATFORM_FALLBACK: Platform[] = [
  { id: "bilibili", label: "哔哩哔哩", hint: "", hosts: [] },
  { id: "douyin", label: "抖音", hint: "", hosts: [] },
  { id: "xiaohongshu", label: "小红书", hint: "", hosts: [] },
  { id: "kuaishou", label: "快手", hint: "", hosts: [] },
];

function describeError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "操作失败，请稍后重试。";
}

function mergeJob(list: Job[], job: Job): Job[] {
  const index = list.findIndex((item) => item.id === job.id);
  if (index === -1) return [job, ...list];
  const next = [...list];
  next[index] = job;
  return next;
}

function HealthPanel({ health }: { health: Health }) {
  return (
    <section className="health" id="health-panel" aria-label="运行环境自检">
      <div className="health__grid">
        {health.checks.map((check) => (
          <div className={`check${check.ok ? "" : " is-bad"}`} key={check.id}>
            <span className="check__dot" aria-hidden="true" />
            <div>
              <span className="check__label">
                {check.label}
                {check.ok ? "" : " · 异常"}
              </span>
              <span className="check__detail">{check.detail}</span>
            </div>
          </div>
        ))}
      </div>
      <p className="health__limits">
        下载并发 {health.limits.download_concurrency} · 解析并发{" "}
        {health.limits.analyze_concurrency} · 队列上限{" "}
        {health.limits.queue_limit} · 单任务 ≤{" "}
        {formatBytes(health.limits.max_bytes) ?? "—"} · 文件保留{" "}
        {health.limits.retention_hours} 小时 · 代理
        {health.proxy_configured ? "已配置" : "未配置"}
      </p>
    </section>
  );
}

function EmptyDesk() {
  return (
    <section className="panel empty" aria-label="等待解析">
      <h2>解析后在这里挑画质。</h2>
      <p>
        提交链接后，这里会列出源站真实可选的画质与音轨；下载任务出现在右侧列表。
      </p>
    </section>
  );
}

export default function App() {
  const [view, setView] = useState(() =>
    location.hash.startsWith("#learn") ? "learn" : "download",
  );
  const [summaryId, setSummaryId] = useState<string | null>(() =>
    location.hash.startsWith("#learn/") ? location.hash.slice(7) : null,
  );
  const [ai, setAi] = useState<AIStatus | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [summaryBusy, setSummaryBusy] = useState(false);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  useEffect(() => {
    if (!preview) return;
    const previous = document.activeElement as HTMLElement | null;
    const dialog = document.querySelector<HTMLElement>(".summary-modal");
    const focusables = () =>
      Array.from(
        dialog?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ??
          [],
      );
    focusables()[0]?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !summaryBusy) setPreview(null);
      if (event.key !== "Tab") return;
      const buttons = focusables();
      const first = buttons[0],
        last = buttons[buttons.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    };
    document.addEventListener("keydown", keydown);
    return () => {
      document.removeEventListener("keydown", keydown);
      previous?.focus();
    };
  }, [preview, summaryBusy]);
  const selectSummary = useCallback((id: string | null) => {
    setSummaryId(id);
    location.hash = id ? `learn/${id}` : "learn";
  }, []);
  useEffect(() => {
    const update = () => {
      setView(location.hash.startsWith("#learn") ? "learn" : "download");
      if (location.hash.startsWith("#learn/"))
        setSummaryId(location.hash.slice(7));
    };
    window.addEventListener("hashchange", update);
    void aiStatus()
      .then(setAi)
      .catch(() => {});
    return () => window.removeEventListener("hashchange", update);
  }, []);

  async function summarize(artifactId: string) {
    if (summaryBusy) return;
    setSummaryBusy(true);
    setSummaryError(null);
    try {
      const history = await listSummaries();
      const existing = history.items.find((s) => s.artifact_id === artifactId);
      if (existing) {
        setView("learn");
        selectSummary(existing.id);
        return;
      }
      const [p, status] = await Promise.all([
        previewSummary(artifactId),
        aiStatus(),
      ]);
      setPreview(p);
      setAi(status);
    } catch (e) {
      setSummaryError(describeError(e));
    } finally {
      setSummaryBusy(false);
    }
  }
  async function confirmSummary() {
    if (!preview || summaryBusy) return;
    setSummaryBusy(true);
    setSummaryError(null);
    try {
      const result = await startSummary(preview.preview_id);
      setPreview(null);
      setView("learn");
      selectSummary(result.id);
    } catch (e) {
      setSummaryError(describeError(e));
    } finally {
      setSummaryBusy(false);
    }
  }
  const [platforms, setPlatforms] = useState<Platform[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [healthOpen, setHealthOpen] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [live, setLive] = useState(false);

  const [url, setUrl] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [parserOpen, setParserOpen] = useState(true);
  const workbenchRef = useRef<HTMLElement>(null);
  const historyOnly = !analysis && jobs.length > 0;
  useEffect(() => {
    const node = workbenchRef.current;
    if (!node || view !== "download") return;
    const resize = () =>
      node.style.setProperty(
        "--download-height",
        `${Math.max(320, window.innerHeight - node.getBoundingClientRect().top - 20)}px`,
      );
    const observer = new ResizeObserver(resize);
    for (const element of document.querySelectorAll(
      ".hero, .masthead, #health-panel",
    ))
      observer.observe(element);
    resize();
    window.addEventListener("resize", resize);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", resize);
    };
  }, [view, parserOpen, historyOnly, healthOpen, analysis?.id, formError]);
  useEffect(() => {
    const header = document.querySelector(".masthead");
    if (!header) return;
    const observer = new ResizeObserver(() =>
      document.documentElement.style.setProperty(
        "--nav-height",
        `${header.getBoundingClientRect().height}px`,
      ),
    );
    observer.observe(header);
    return () => observer.disconnect();
  }, []);
  const compactedAnalysis = useRef<string | null>(null);
  useEffect(() => {
    if (!analysis || compactedAnalysis.current === analysis.id) return;
    if (analysis.status === "succeeded" && analysis.options.length > 0) {
      compactedAnalysis.current = analysis.id;
      setParserOpen(false);
    } else if (analysis.status === "failed") setParserOpen(true);
  }, [analysis]);
  const [selectedOptionId, setSelectedOptionId] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [queued, setQueued] = useState(false);

  const [pending, setPending] = useState<string | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    void (async () => {
      const [healthResult, platformResult, jobResult] =
        await Promise.allSettled([getHealth(), getPlatforms(), listJobs()]);
      if (!alive) return;
      if (healthResult.status === "fulfilled") {
        setHealth(healthResult.value);
        setHealthError(null);
      } else {
        setHealthError(describeError(healthResult.reason));
      }
      if (platformResult.status === "fulfilled")
        setPlatforms(platformResult.value);
      if (jobResult.status === "fulfilled") setJobs(jobResult.value);
      else setJobError(describeError(jobResult.reason));
    })();
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const source = new EventSource("/api/events");
    const onOpen = () => setLive(true);
    const onError = () => setLive(false);
    const onJobUpdated = (event: Event) => {
      try {
        const job = JSON.parse((event as MessageEvent<string>).data) as Job;
        setJobs((prev) => mergeJob(prev, job));
      } catch {
        /* 忽略无法解析的事件 */
      }
    };
    const onJobRemoved = (event: Event) => {
      try {
        const payload = JSON.parse((event as MessageEvent<string>).data) as {
          id?: string;
        };
        if (payload.id)
          setJobs((prev) => prev.filter((job) => job.id !== payload.id));
      } catch {
        /* 忽略无法解析的事件 */
      }
    };
    const onAnalysisUpdated = (event: Event) => {
      try {
        const fresh = JSON.parse(
          (event as MessageEvent<string>).data,
        ) as Analysis;
        setAnalysis((prev) => (prev && prev.id === fresh.id ? fresh : prev));
      } catch {
        /* 忽略无法解析的事件 */
      }
    };

    source.addEventListener("open", onOpen);
    source.addEventListener("error", onError);
    source.addEventListener("job.updated", onJobUpdated);
    source.addEventListener("job.removed", onJobRemoved);
    source.addEventListener("analysis.updated", onAnalysisUpdated);
    return () => source.close();
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => {
      listJobs()
        .then(setJobs)
        .catch(() => {
          /* 保持现有列表，等待下一次同步 */
        });
    }, 8000);
    return () => window.clearInterval(timer);
  }, []);

  const analysisActive =
    analysis?.status === "queued" || analysis?.status === "extracting";
  useEffect(() => {
    if (!analysis || !analysisActive) return;
    const analysisId = analysis.id;
    const timer = window.setInterval(() => {
      getAnalysis(analysisId)
        .then((fresh) =>
          setAnalysis((prev) => (prev && prev.id === fresh.id ? fresh : prev)),
        )
        .catch(() => {
          /* SSE 断线时继续轮询 */
        });
    }, 2500);
    return () => window.clearInterval(timer);
  }, [analysis, analysisActive]);

  useEffect(() => {
    setQueued(false);
    setStartError(null);
  }, [analysis?.id]);

  useEffect(() => {
    if (!analysis) {
      setSelectedOptionId(null);
      return;
    }
    setSelectedOptionId((current) =>
      current && analysis.options.some((option) => option.id === current)
        ? current
        : (analysis.options[0]?.id ?? null),
    );
  }, [analysis]);

  const detected = useMemo(
    () =>
      url.trim() && platforms.length ? detectPlatform(url, platforms) : null,
    [url, platforms],
  );

  const engineLabel = health
    ? health.status === "ok"
      ? "环境就绪"
      : "依赖异常"
    : healthError
      ? "服务未连接"
      : "检测中";
  const engineClass = health
    ? health.status === "ok"
      ? "is-ok"
      : "is-bad"
    : healthError
      ? "is-bad"
      : "is-wait";

  const heroPlatforms = platforms.length > 0 ? platforms : PLATFORM_FALLBACK;

  async function runAnalysis(target: string) {
    setAnalyzing(true);
    setFormError(null);
    setStartError(null);
    setQueued(false);
    try {
      const result = await createAnalysis(target);
      setAnalysis(result);
    } catch (error) {
      setFormError(describeError(error));
      setParserOpen(true);
    } finally {
      setAnalyzing(false);
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (analyzing) return;
    const target = url.trim();
    if (!target) {
      setFormError("先粘贴一个视频链接。");
      return;
    }
    void runAnalysis(target);
  }

  async function handleStart() {
    if (!analysis || !selectedOptionId || starting) return;
    setStarting(true);
    setStartError(null);
    try {
      const job = await createJob(analysis.id, selectedOptionId);
      setJobs((prev) => mergeJob(prev, job));
      setQueued(true);
    } catch (error) {
      setStartError(describeError(error));
    } finally {
      setStarting(false);
    }
  }

  async function runJobAction(
    jobId: string,
    action: "cancel" | "retry" | "delete",
  ) {
    setPending(`${jobId}:${action}`);
    setJobError(null);
    setConfirmDeleteId(null);
    try {
      if (action === "delete") {
        await deleteJob(jobId);
        setJobs((prev) => prev.filter((job) => job.id !== jobId));
      } else {
        const job =
          action === "cancel" ? await cancelJob(jobId) : await retryJob(jobId);
        setJobs((prev) => mergeJob(prev, job));
      }
    } catch (error) {
      setJobError(describeError(error));
    } finally {
      setPending(null);
    }
  }

  function handleDeleteRequest(jobId: string) {
    if (confirmDeleteId === jobId) {
      void runJobAction(jobId, "delete");
      return;
    }
    setConfirmDeleteId(jobId);
  }

  return (
    <div
      className={`shell ${view === "learn" ? "shell--learning" : "shell--download"} ${!parserOpen ? "is-compact-download" : ""} ${historyOnly ? "has-download-history" : ""}`}
    >
      <header className="masthead">
        <div className="brand">
          <BrandMark />
          <div className="brand__text">
            <span className="brand__name">视频坞</span>
            <span className="brand__latin">ClipSave · 视频下载与总结</span>
          </div>
        </div>
        <nav className="topnav" aria-label="主导航">
          <a
            href="#workbench"
            aria-current={view === "download" ? "page" : undefined}
          >
            视频下载
          </a>
          <a href="#learn" aria-current={view === "learn" ? "page" : undefined}>
            学习笔记
          </a>
        </nav>
        <div className="masthead__right">
          <AccountPanel />
          <span className="quota-chip">
            {ai?.configured
              ? "AI 总结已就绪"
              : "下载永久免费"}
          </span>
          <button
            type="button"
            className={`engine-chip ${engineClass}`}
            onClick={() => setHealthOpen((value) => !value)}
            aria-expanded={healthOpen}
            aria-controls="health-panel"
          >
            <span className="engine-chip__dot" aria-hidden="true" />
            {engineLabel}
            <ChevronDownIcon
              width={14}
              height={14}
              className="engine-chip__chevron"
            />
          </button>
        </div>
      </header>

      {healthOpen ? (
        health ? (
          <HealthPanel health={health} />
        ) : (
          <div className="notice notice--error shell__notice" role="alert">
            <AlertIcon width={16} height={16} />
            <span>{healthError ?? "正在检测本机运行环境…"}</span>
          </div>
        )
      ) : null}

      <main>
        {summaryError ? (
          <div className="notice notice--error" role="alert">
            {summaryError}
            <button
              className="btn btn--quiet btn--small"
              onClick={() => setSummaryError(null)}
            >
              关闭
            </button>
          </div>
        ) : null}
        {view === "learn" ? (
          <LearningDesk
            selection={summaryId}
            onSelect={selectSummary}
            onDownloadSource={(sourceUrl) => {
              setUrl(sourceUrl);
              setAnalysis(null);
              setFormError(null);
              setParserOpen(true);
              location.hash = "workbench";
              window.setTimeout(
                () => document.getElementById("video-url")?.focus(),
                0,
              );
            }}
          />
        ) : (
          <>
            <section
              className={`hero ${parserOpen ? "is-expanded" : "is-collapsed"}`}
              aria-label="解析视频链接"
            >
              <div className="hero__copy" hidden={!parserOpen || historyOnly}>
                <h1 id="hero-title">
                  喜欢的视频，<span className="mark">一键存到本地。</span>
                </h1>
                <p className="lede">
                  粘贴链接，立刻看到源站真实画质，一键保存为 MP4 或
                  MP3，无需注册。
                </p>
              </div>

              {!parserOpen && (
                <div className="parser-compact panel">
                  <span className="parser-compact__status">已解析</span>
                  <span
                    className="parser-compact__title"
                    title={analysis?.title || url}
                  >
                    {analysis?.title || url}
                  </span>
                  <button
                    className="btn btn--ghost btn--small"
                    onClick={() => {
                      setParserOpen(true);
                      window.setTimeout(
                        () => document.getElementById("video-url")?.focus(),
                        0,
                      );
                    }}
                  >
                    更换链接
                  </button>
                </div>
              )}
              <form
                hidden={!parserOpen}
                className="panel parser"
                onSubmit={handleSubmit}
                noValidate
              >
                <div className="panel__head">
                  <h2 className="panel__title">解析链接</h2>
                  {analysis?.status === "succeeded" && (
                    <button
                      className="btn btn--quiet btn--small"
                      type="button"
                      onClick={() => setParserOpen(false)}
                    >
                      收起输入
                    </button>
                  )}
                </div>
                <label className="sr-only" htmlFor="video-url">
                  视频链接
                </label>
                <div className="url-field">
                  <LinkIcon
                    className="url-field__icon"
                    width={18}
                    height={18}
                  />
                  <input
                    id="video-url"
                    name="url"
                    type="url"
                    inputMode="url"
                    autoComplete="off"
                    spellCheck={false}
                    maxLength={2048}
                    placeholder="粘贴哔哩哔哩 / 抖音 / 小红书 / 快手视频链接"
                    value={url}
                    onChange={(event) => {
                      setUrl(event.target.value);
                      if (formError) setFormError(null);
                    }}
                  />
                  <button
                    type="submit"
                    className={`btn btn--primary${analyzing ? " is-loading" : ""}`}
                    disabled={analyzing}
                  >
                    {analyzing ? "解析中" : "解析链接"}
                    {analyzing ? null : (
                      <ArrowRightIcon width={16} height={16} />
                    )}
                  </button>
                </div>

                {url.trim().length === 0 ? (
                  <p className="field-hint">
                    <ShieldIcon width={14} height={14} />
                    下载无需登录，文件保存在本机；AI 总结由你主动开启。
                  </p>
                ) : detected ? (
                  <p className="field-hint is-detected">
                    <CheckIcon width={14} height={14} />
                    识别到 {platformLabel(detected, platforms)}，可以提交解析。
                  </p>
                ) : (
                  <p className="field-hint is-warn">
                    <AlertIcon width={14} height={14} />
                    暂未识别该域名，目前支持哔哩哔哩、抖音、小红书、快手。
                  </p>
                )}

                {formError ? (
                  <div
                    className="notice notice--error parser__error"
                    role="alert"
                  >
                    <AlertIcon width={16} height={16} />
                    <span>{formError}</span>
                  </div>
                ) : null}
              </form>

              <ul
                hidden={!parserOpen || historyOnly}
                className="platforms"
                aria-label="支持平台"
              >
                {heroPlatforms.map((platform) => (
                  <li
                    className="platform-pill"
                    key={platform.id}
                    title={platform.hint || undefined}
                  >
                    <span className="platform-pill__dot" aria-hidden="true" />
                    {platform.label}
                  </li>
                ))}
              </ul>
            </section>

            <section
              ref={workbenchRef}
              className={`workbench ${historyOnly ? "workbench--library" : ""}`}
              id="workbench"
              aria-label="解析与下载工作台"
            >
              <div className="workbench__main">
                {analysis ? (
                  <AnalysisCard
                    analysis={analysis}
                    platforms={platforms}
                    selectedOptionId={selectedOptionId}
                    starting={starting}
                    queued={queued}
                    startError={startError}
                    onSelect={setSelectedOptionId}
                    onStart={() => {
                      void handleStart();
                    }}
                    onRetry={() => {
                      void runAnalysis(analysis.url);
                    }}
                  />
                ) : (
                  <EmptyDesk />
                )}
              </div>

              <aside className="workbench__side">
                <JobsPanel
                  jobs={jobs}
                  platforms={platforms}
                  live={live}
                  pending={pending}
                  confirmDeleteId={confirmDeleteId}
                  error={jobError}
                  onCancel={(jobId) => {
                    void runJobAction(jobId, "cancel");
                  }}
                  onRetry={(jobId) => {
                    void runJobAction(jobId, "retry");
                  }}
                  onDelete={handleDeleteRequest}
                  onSummarize={(artifactId) => {
                    void summarize(artifactId);
                  }}
                  summaryBusy={summaryBusy}
                />
              </aside>
            </section>
          </>
        )}
      </main>
      {preview ? (
        <div className="summary-modal-backdrop">
          <section
            className="panel summary-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="summary-confirm-title"
          >
            <h2 id="summary-confirm-title">生成学习总结</h2>
            <h3>{preview.title}</h3>
            <p>
              {preview.transcript_source?.kind === "subtitle"
                ? "已找到可用平台字幕。仅将字幕文字发送到 DeepSeek 生成笔记，直接使用平台时间戳，无需语音识别和本机对齐。"
                : "未找到可用平台字幕。音频及转录将发送到 DeepSeek，本机 WhisperX 为原文生成逐句定位。"}
            </p>
            <p className="field-note">
              来源：{preview.transcript_source?.label ?? "云端转写 · WhisperX 音频对齐"}
              {preview.transcript_source?.language ? ` · ${preview.transcript_source.language}` : ""}
              {preview.transcript_source?.subtitle_type === "automatic" ? " · 自动字幕可能存在识别错误" : ""}
              {preview.transcript_source?.fallback_reason ? `。${preview.transcript_source.fallback_reason}` : ""}
            </p>
            <dl>
              <dt>转写费用估算</dt>
              <dd>约 ¥{preview.estimated_asr_yuan.toFixed(3)}，另加总结费用</dd>
              <dt>本次预算预留上限</dt>
              <dd>¥{preview.budget_yuan}（实际费用以服务商账单为准）</dd>
            </dl>
            {ai && (!ai.configured || (preview.requires_alignment !== false && !ai.alignment_ready)) ? (
              <p className="notice notice--error">{ai.detail}</p>
            ) : null}
            <p className="field-note">
              笔记与关联的学习资料保留至主动清理，会占用本机磁盘。总结基于字幕或音频转录，不分析视频画面。
            </p>
            <div className="note-toolbar">
              <button
                className="btn btn--ghost"
                disabled={summaryBusy}
                onClick={() => setPreview(null)}
              >
                返回
              </button>
              <button
                className="btn btn--primary"
                disabled={summaryBusy || !ai?.configured || (preview.requires_alignment !== false && !ai.alignment_ready)}
                onClick={() => {
                  void confirmSummary();
                }}
              >
                {summaryBusy ? "正在创建…" : "同意云端处理并开始"}
              </button>
            </div>
          </section>
        </div>
      ) : null}

      <footer className="footer">
        <p>
          <strong>视频坞 ClipSave</strong> · 基于 yt-dlp 与 FFmpeg ·
          下载永久免费 · 请仅下载你拥有权利的内容
        </p>
      </footer>
    </div>
  );
}

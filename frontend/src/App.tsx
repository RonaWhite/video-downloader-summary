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
import type { Analysis, Job, Platform } from "./api";
import { AnalysisCard } from "./components/AnalysisCard";
import { AccountPanel } from "./components/AccountPanel";
import { MembershipPanel } from "./components/MembershipPanel";
import { JobsPanel } from "./components/JobsPanel";
import { LearningDesk } from "./components/LearningDesk";
import {
  aiStatus,
  listSummaries,
  previewSummary,
  startSummary,
} from "./summaryApi";
import type { AIStatus, Preview } from "./summaryApi";
import { detectPlatform, extractShareUrl, platformLabel } from "./format";
import {
  AlertIcon,
  ArrowRightIcon,
  BrandMark,
  CheckIcon,
  LinkIcon,
  ShieldIcon,
} from "./icons";

const PLATFORM_FALLBACK: Platform[] = [
  { id: "bilibili", label: "哔哩哔哩", hint: "", hosts: [] },
  { id: "douyin", label: "抖音", hint: "", hosts: [] },
  { id: "xiaohongshu", label: "小红书", hint: "", hosts: [] },
  { id: "kuaishou", label: "快手", hint: "", hosts: [] },
];

/** 记住当前解析结果，同页离开静态说明页再回来时能恢复。 */
const ANALYSIS_STORAGE_KEY = "clipsave-analysis";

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
  /** 递增即请求账号窗口自己打开：生成总结反正要登录，别让用户自己去右上角找。 */
  const [accountRequest, setAccountRequest] = useState(0);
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
      // 不是所有人都会去右上角找入口：既然总结必须登录，先问一句账号，登录成功再说。
      const status = await aiStatus();
      setAi(status);
      if (status.requires_login && !status.signed_in) {
        setAccountRequest((n) => n + 1);
        return;
      }
      const history = await listSummaries();
      const existing = history.items.find((s) => s.artifact_id === artifactId);
      if (existing) {
        setView("learn");
        selectSummary(existing.id);
        return;
      }
      setPreview(await previewSummary(artifactId));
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
      void aiStatus()
        .then(setAi)
        .catch(() => {});
    } catch (e) {
      // 会话在这期间过期了：收掉预览框，直接把登录窗口递到用户面前。
      if (e instanceof ApiError && e.code === "login_required") {
        setPreview(null);
        setAccountRequest((n) => n + 1);
        return;
      }
      setSummaryError(describeError(e));
    } finally {
      setSummaryBusy(false);
    }
  }
  const [platforms, setPlatforms] = useState<Platform[]>([]);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [live, setLive] = useState(false);

  const [url, setUrl] = useState("");
  const [pastedFromShare, setPastedFromShare] = useState(false);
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
    for (const element of document.querySelectorAll(".hero, .masthead"))
      observer.observe(element);
    resize();
    window.addEventListener("resize", resize);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", resize);
    };
  }, [view, parserOpen, historyOnly, analysis?.id, formError]);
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
    // 必须在任何 await 之前同步读出来：下面的「同步分析 id」effect 会在挂载时
    // 先把默认的空 analysis 写回，晚读就把待恢复的记录清掉了。
    const savedId = window.sessionStorage.getItem(ANALYSIS_STORAGE_KEY);
    void (async () => {
      const [healthResult, platformResult, jobResult] = await Promise.allSettled(
        [getHealth(), getPlatforms(), listJobs()],
      );
      if (!alive) return;
      // 健康检查只用来发现「服务没起来」，正常时不打扰界面。
      setHealthError(
        healthResult.status === "rejected"
          ? describeError(healthResult.reason)
          : null,
      );
      if (platformResult.status === "fulfilled")
        setPlatforms(platformResult.value);
      if (jobResult.status === "fulfilled") setJobs(jobResult.value);
      else setJobError(describeError(jobResult.reason));

      // 去「总结介绍」页面再回来时，把上次的解析结果取回来，避免重新粘贴。
      if (savedId) {
        try {
          const fresh = await getAnalysis(savedId);
          if (alive) {
            setAnalysis(fresh);
            setUrl(fresh.url);
          }
        } catch {
          /* 解析记录已过期，直接丢弃 */
          window.sessionStorage.removeItem(ANALYSIS_STORAGE_KEY);
        }
      }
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

  useEffect(() => {
    if (analysis?.id)
      window.sessionStorage.setItem(ANALYSIS_STORAGE_KEY, analysis.id);
    else window.sessionStorage.removeItem(ANALYSIS_STORAGE_KEY);
  }, [analysis?.id]);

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
    const extracted = extractShareUrl(url);
    const target = (extracted ?? url).trim();
    if (!target) {
      setFormError("先粘贴一个视频链接。");
      return;
    }
    if (extracted) {
      setUrl(extracted);
      setPastedFromShare(true);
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
          {/* 静态说明页，和主应用同页跳转；当前解析结果会先存进 sessionStorage，
              从说明页点「返回首页」时再取回来。 */}
          <a className="topnav__guide" href="/ai-summary/">
            总结介绍
          </a>
        </nav>
        <div className="masthead__right">
          <MembershipPanel />
          <AccountPanel openSignal={accountRequest} />
        </div>
      </header>

      {healthError ? (
        <div className="notice notice--error shell__notice" role="alert">
          <AlertIcon width={16} height={16} />
          <span>服务未连接：{healthError}</span>
        </div>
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
              <div className="hero__copy" hidden={!parserOpen}>
                <h1 id="hero-title">
                  喜欢的视频，<span className="mark">一键存到本地。</span>
                </h1>
                <p className="lede">
                  粘贴链接，立刻看到源站真实画质，一键保存为 MP4 或 MP3。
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
                    maxLength={4096}
                    placeholder="粘贴哔哩哔哩 / 抖音 / 小红书 / 快手视频链接（分享文案可直接粘）"
                    value={url}
                    onChange={(event) => {
                      setUrl(event.target.value);
                      setPastedFromShare(false);
                      if (formError) setFormError(null);
                    }}
                    onPaste={(event) => {
                      const text = event.clipboardData.getData("text");
                      const extracted = extractShareUrl(text);
                      if (!extracted) return;
                      event.preventDefault();
                      setUrl(extracted);
                      setPastedFromShare(true);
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
                    {pastedFromShare
                      ? `已自动去掉分享文案里的文字，识别到 ${platformLabel(detected, platforms)}，可以提交解析。`
                      : `识别到 ${platformLabel(detected, platforms)}，可以提交解析。`}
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

              <ul
                className="hero-proof"
                hidden={!parserOpen}
                aria-label="免费额度与会员权益"
              >
                <li>
                  <strong>下载免费</strong>
                  不限次数、不用登录
                </li>
                <li>
                  <strong>每日 3 次</strong>
                  AI 学习总结
                </li>
                <li>
                  <strong>¥14.99 / 30 天</strong>
                  会员总结不限次
                </li>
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
            {ai?.quota?.limited ? (
              <dl>
                <dt>今日免费额度</dt>
                <dd>
                  剩余 {ai.quota.remaining} / {ai.quota.limit} 次
                  {ai.quota.remaining === 0 ? "（明天自动恢复）" : "（每次生成学习总结占 1 次）"}
                </dd>
              </dl>
            ) : null}
            {ai && ai.requires_login && !ai.signed_in ? (
              <p className="notice notice--error">
                学习总结要登录账号才能用（下载不用登录）。
              </p>
            ) : null}
            {ai && (!ai.configured || (preview.requires_alignment !== false && !ai.alignment_ready)) ? (
              <p className="notice notice--error">{ai.detail}</p>
            ) : null}
            {ai?.quota?.limited && ai.quota.remaining === 0 ? (
              <p className="notice notice--error">
                今天的 {ai.quota.limit} 次免费学习总结已经用完，明天会自动恢复；视频下载仍然免费、不限次数。
              </p>
            ) : null}
            <p className="field-note">
              笔记会一直保留，随时可以在「我的学习笔记」里删掉；关联的音视频也会一起留着。总结基于字幕或音频转录，不分析视频画面。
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
                disabled={summaryBusy || !ai?.configured || (preview.requires_alignment !== false && !ai.alignment_ready) || ai?.quota?.remaining === 0}
                onClick={() => {
                  if (ai?.requires_login === true && ai?.signed_in !== true) {
                    setPreview(null);
                    setAccountRequest((n) => n + 1);
                    return;
                  }
                  void confirmSummary();
                }}
              >
                {summaryBusy
                  ? "正在创建…"
                  : ai?.requires_login === true && ai?.signed_in !== true
                    ? "先登录一下"
                    : ai?.quota?.remaining === 0
                      ? "今日免费次数已用完"
                      : "同意云端处理并开始"}
              </button>
            </div>
          </section>
        </div>
      ) : null}

      <footer className="footer">
        <nav className="footer-links" aria-label="视频下载与总结教程">
          <a href="/download/bilibili/">B站视频下载</a>
          <a href="/download/douyin/">抖音视频下载</a>
          <a href="/download/xiaohongshu/">小红书视频下载</a>
          <a href="/download/kuaishou/">快手视频下载</a>
          <a href="/video-to-mp3/">视频转 MP3</a>
          <a href="/ai-summary/">AI 视频总结</a>
          <a href="/about/">关于</a>
          <a href="/faq/">常见问题</a>
        </nav>
        <p>
          <strong>视频坞 ClipSave</strong> · 基于 yt-dlp 与 FFmpeg ·
          下载永久免费 · 请仅下载你拥有权利的内容
        </p>
      </footer>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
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
import { JobsPanel } from "./components/JobsPanel";
import { detectPlatform, formatBytes, platformLabel } from "./format";
import {
  AlertIcon,
  ArrowRightIcon,
  BrandMark,
  CheckIcon,
  ChevronDownIcon,
  ClockIcon,
  LinkIcon,
  ShieldIcon,
} from "./icons";

const PLATFORM_FALLBACK: Platform[] = [
  { id: "bilibili", label: "哔哩哔哩", hint: "", hosts: [] },
  { id: "douyin", label: "抖音", hint: "", hosts: [] },
  { id: "xiaohongshu", label: "小红书", hint: "", hosts: [] },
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
        下载并发 {health.limits.download_concurrency} · 解析并发 {health.limits.analyze_concurrency} · 队列上限{" "}
        {health.limits.queue_limit} · 单任务 ≤ {formatBytes(health.limits.max_bytes) ?? "—"} · 文件保留{" "}
        {health.limits.retention_hours} 小时 · 代理{health.proxy_configured ? "已配置" : "未配置"}
      </p>
    </section>
  );
}

function EmptyDesk() {
  return (
    <section className="panel empty" aria-label="等待解析">
      <div className="empty__rule">
        <span>WORKBENCH</span>
      </div>
      <h2>先看清有什么，再决定留下什么。</h2>
      <p>提交链接后，这里会列出源站实际提供的分辨率与音频格式。没有预填示例，也不虚构画质。</p>
      <ul className="empty__steps">
        <li>
          <span>01</span>粘贴哔哩哔哩、抖音或小红书链接
        </li>
        <li>
          <span>02</span>选择视频画质，或只保留音轨
        </li>
        <li>
          <span>03</span>下载到本机，有效期内可重复取回
        </li>
      </ul>
    </section>
  );
}

export default function App() {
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
      const [healthResult, platformResult, jobResult] = await Promise.allSettled([
        getHealth(),
        getPlatforms(),
        listJobs(),
      ]);
      if (!alive) return;
      if (healthResult.status === "fulfilled") {
        setHealth(healthResult.value);
        setHealthError(null);
      } else {
        setHealthError(describeError(healthResult.reason));
      }
      if (platformResult.status === "fulfilled") setPlatforms(platformResult.value);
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
        const payload = JSON.parse((event as MessageEvent<string>).data) as { id?: string };
        if (payload.id) setJobs((prev) => prev.filter((job) => job.id !== payload.id));
      } catch {
        /* 忽略无法解析的事件 */
      }
    };
    const onAnalysisUpdated = (event: Event) => {
      try {
        const fresh = JSON.parse((event as MessageEvent<string>).data) as Analysis;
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

  const analysisActive = analysis?.status === "queued" || analysis?.status === "extracting";
  useEffect(() => {
    if (!analysis || !analysisActive) return;
    const analysisId = analysis.id;
    const timer = window.setInterval(() => {
      getAnalysis(analysisId)
        .then((fresh) => setAnalysis((prev) => (prev && prev.id === fresh.id ? fresh : prev)))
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
    () => (url.trim() && platforms.length ? detectPlatform(url, platforms) : null),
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

  async function runJobAction(jobId: string, action: "cancel" | "retry" | "delete") {
    setPending(`${jobId}:${action}`);
    setJobError(null);
    setConfirmDeleteId(null);
    try {
      if (action === "delete") {
        await deleteJob(jobId);
        setJobs((prev) => prev.filter((job) => job.id !== jobId));
      } else {
        const job = action === "cancel" ? await cancelJob(jobId) : await retryJob(jobId);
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
    <div className="shell">
      <header className="masthead">
        <div className="brand">
          <BrandMark />
          <div className="brand__text">
            <span className="brand__name">拾流</span>
            <span className="brand__latin">StreamDock · 本机视频留存</span>
          </div>
        </div>
        <div className="masthead__right">
          <span className="host-chip">
            <ShieldIcon width={13} height={13} />
            127.0.0.1 · 仅本机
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
            <ChevronDownIcon width={14} height={14} className="engine-chip__chevron" />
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
        <section className="hero" aria-labelledby="hero-title">
          <div className="hero__copy">
            <p className="eyebrow">本机视频留存工具 / LOCAL ONLY</p>
            <h1 id="hero-title">
              把值得留下的，
              <br />
              <span className="mark">留在本地。</span>
            </h1>
            <p className="lede">
              粘贴哔哩哔哩、抖音或小红书的单条视频链接。拾流在这台电脑上解析、下载、转码，导出为视频或音频文件——不登录账号，不上传云端。
            </p>
            <div className="platforms-block">
              <span className="platforms__label">目前支持</span>
              <ul className="platforms">
                {heroPlatforms.map((platform) => (
                  <li className="platform-pill" key={platform.id} title={platform.hint || undefined}>
                    <span className="platform-pill__dot" aria-hidden="true" />
                    {platform.label}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <aside className="hero__note">
            <p className="note__label">HOW IT WORKS</p>
            <ol className="steps">
              <li>
                <span className="steps__num">01</span>
                <span>粘贴单条视频链接，自动识别平台。</span>
              </li>
              <li>
                <span className="steps__num">02</span>
                <span>只展示源站真实可得的画质与音轨。</span>
              </li>
              <li>
                <span className="steps__num">03</span>
                <span>下载到本机，有效期内可重复取回。</span>
              </li>
            </ol>
            <p className="note__foot">
              <ClockIcon width={14} height={14} />
              <span>
                {health
                  ? `单任务 ≤ ${formatBytes(health.limits.max_bytes) ?? "—"} · 文件保留 ${health.limits.retention_hours} 小时`
                  : "单任务限额与文件保留时间由本机配置决定"}
              </span>
            </p>
          </aside>
        </section>

        <section className="workbench" aria-label="解析与下载工作台">
          <div className="workbench__main">
            <form className="panel parser" onSubmit={handleSubmit} noValidate>
              <div className="panel__head">
                <h2 className="panel__title">解析链接</h2>
                <span className="panel__hint">01 / SINGLE LINK</span>
              </div>
              <label className="sr-only" htmlFor="video-url">
                视频链接
              </label>
              <div className="url-field">
                <LinkIcon className="url-field__icon" width={18} height={18} />
                <input
                  id="video-url"
                  name="url"
                  type="url"
                  inputMode="url"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={2048}
                  placeholder="粘贴哔哩哔哩 / 抖音 / 小红书视频链接"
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
                  {analyzing ? null : <ArrowRightIcon width={16} height={16} />}
                </button>
              </div>

              {url.trim().length === 0 ? (
                <p className="field-hint">
                  <ShieldIcon width={14} height={14} />
                  解析与下载都在这台电脑上完成，不上传云端。
                </p>
              ) : detected ? (
                <p className="field-hint is-detected">
                  <CheckIcon width={14} height={14} />
                  识别到 {platformLabel(detected, platforms)}，可以提交解析。
                </p>
              ) : (
                <p className="field-hint is-warn">
                  <AlertIcon width={14} height={14} />
                  暂未识别该域名，目前仅支持哔哩哔哩、抖音、小红书。
                </p>
              )}

              {formError ? (
                <div className="notice notice--error parser__error" role="alert">
                  <AlertIcon width={16} height={16} />
                  <span>{formError}</span>
                </div>
              ) : null}
            </form>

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
            />
          </aside>
        </section>
      </main>

      <footer className="footer">
        <p>
          <strong>拾流 StreamDock</strong> · 基于 yt-dlp 与 FFmpeg 的本机封装
          <span className="footer__sep">/</span>
          仅监听 127.0.0.1，不提供公网服务
        </p>
        <p>请仅下载你拥有权利或已获授权的内容。</p>
      </footer>
    </div>
  );
}

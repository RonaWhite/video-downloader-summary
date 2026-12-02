import type { Job, Platform } from "../api";
import {
  formatBytes,
  formatEta,
  formatExpiry,
  formatSpeed,
  isJobActive,
  jobProgressPercent,
  jobStatusLabel,
  jobStatusTone,
  platformLabel,
} from "../format";
import { AlertIcon, DownloadIcon, RetryIcon, TrashIcon, XIcon } from "../icons";
import { Badge } from "./Badge";

interface JobsPanelProps {
  jobs: Job[];
  platforms: Platform[];
  live: boolean;
  pending: string | null;
  confirmDeleteId: string | null;
  error: string | null;
  onCancel: (jobId: string) => void;
  onRetry: (jobId: string) => void;
  onDelete: (jobId: string) => void;
}

function ProgressBlock({ job }: { job: Job }) {
  const progress = job.progress;
  const percent = jobProgressPercent(progress);
  const postprocessing = job.status === "postprocessing";
  const indeterminate = postprocessing || percent === null;
  const downloaded = formatBytes(progress?.downloaded_bytes);
  const total = formatBytes(progress?.total_bytes);
  const speed = formatSpeed(progress?.speed_bps);
  const eta = formatEta(progress?.eta_seconds);
  const fragments = progress?.fragment_count
    ? `${progress.fragment_index ?? 0}/${progress.fragment_count} 分片`
    : null;
  const detail = postprocessing ? "完成后自动执行 FFprobe 校验" : [speed, eta, fragments].filter(Boolean).join(" · ");

  return (
    <div className="progress">
      <div
        className="progress__track"
        role="progressbar"
        aria-label={postprocessing ? "合并转码进度" : "下载进度"}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={indeterminate ? undefined : Math.round(percent ?? 0)}
      >
        <span
          className={`progress__fill${indeterminate ? " is-indeterminate" : ""}`}
          style={indeterminate ? undefined : { width: `${percent ?? 0}%` }}
        />
      </div>
      <div className="progress__stats">
        <span>
          {postprocessing ? (
            "FFmpeg 正在合并 / 转码"
          ) : downloaded ? (
            <>
              已下载 <strong>{downloaded}</strong>
              {total ? ` / ${total}` : ""}
            </>
          ) : (
            "正在连接源站…"
          )}
        </span>
        <span>{detail}</span>
      </div>
    </div>
  );
}

function ArtifactBlock({ job }: { job: Job }) {
  const artifact = job.artifact;
  if (!artifact) return null;
  const meta = [formatBytes(artifact.size), formatExpiry(artifact.expires_at)].filter(Boolean).join(" · ");
  return (
    <div className="artifact">
      <div className="artifact__info">
        <p className="artifact__name" title={artifact.filename}>
          {artifact.filename}
        </p>
        <p className="artifact__meta">{meta}</p>
      </div>
      <a className="btn btn--download" href={artifact.download_url} download>
        <DownloadIcon width={15} height={15} />
        下载文件
      </a>
    </div>
  );
}

function JobRow({
  job,
  index,
  platforms,
  pending,
  confirming,
  onCancel,
  onRetry,
  onDelete,
}: {
  job: Job;
  index: number;
  platforms: Platform[];
  pending: string | null;
  confirming: boolean;
  onCancel: () => void;
  onRetry: () => void;
  onDelete: () => void;
}) {
  const busy = pending !== null && pending.startsWith(`${job.id}:`);
  const active = isJobActive(job.status);
  const optionMeta = job.option.label
    ? `${job.option.label}${job.option.ext ? ` · ${job.option.ext.toUpperCase()}` : ""}`
    : "默认格式";
  const removable = job.status === "succeeded" || job.status === "failed" || job.status === "cancelled";

  return (
    <li className="job">
      <div className="job__top">
        <span className="job__index" aria-hidden="true">
          {String(index + 1).padStart(2, "0")}
        </span>
        <div className="job__main">
          <p className="job__title">{job.title || "未命名视频"}</p>
          <div className="job__meta">
            <span>{platformLabel(job.platform, platforms)}</span>
            <span>{optionMeta}</span>
          </div>
        </div>
        <Badge tone={jobStatusTone(job.status)} pulse={job.status === "downloading"}>
          {jobStatusLabel(job.status)}
        </Badge>
      </div>

      {job.status === "downloading" || job.status === "postprocessing" ? <ProgressBlock job={job} /> : null}

      {job.status === "queued" ? <p className="job__muted">等待空闲下载位…</p> : null}
      {job.status === "cancelling" ? <p className="job__muted">正在终止进程并清理临时文件…</p> : null}
      {job.status === "cancelled" ? <p className="job__muted">任务已取消，未保留文件。</p> : null}

      {job.status === "succeeded" ? <ArtifactBlock job={job} /> : null}

      {job.status === "failed" && job.error ? (
        <p className="job__error">
          <AlertIcon width={14} height={14} />
          <span>{job.error.message}</span>
        </p>
      ) : null}

      <div className="job__actions">
        {active && job.status !== "cancelling" ? (
          <button type="button" className="btn btn--small btn--ghost" onClick={onCancel} disabled={busy}>
            <XIcon width={14} height={14} />
            取消
          </button>
        ) : null}

        {job.status === "failed" || job.status === "cancelled" ? (
          <button type="button" className="btn btn--small btn--ghost" onClick={onRetry} disabled={busy}>
            <RetryIcon width={14} height={14} />
            重试
          </button>
        ) : null}

        {removable ? (
          <button
            type="button"
            className={`btn btn--small ${confirming ? "btn--danger-solid" : "btn--quiet"}`}
            onClick={onDelete}
            disabled={busy}
            title="删除任务记录与已生成的文件"
          >
            <TrashIcon width={14} height={14} />
            {confirming ? "确认删除" : "删除记录"}
          </button>
        ) : null}

        {busy ? <span className="job__busy">处理中…</span> : null}
      </div>

      {confirming ? <p className="job__confirm">再次点击将同时删除任务记录与本地文件。</p> : null}
    </li>
  );
}

export function JobsPanel({
  jobs,
  platforms,
  live,
  pending,
  confirmDeleteId,
  error,
  onCancel,
  onRetry,
  onDelete,
}: JobsPanelProps) {
  return (
    <section className="panel jobs" aria-labelledby="jobs-title">
      <header className="jobs__head">
        <h2 className="jobs__title" id="jobs-title">
          我的下载
          <span className="jobs__count">{String(jobs.length).padStart(2, "0")}</span>
          <span className="jobs__tag">免费 · 不限次数</span>
        </h2>
        <span className={`live${live ? " is-on" : ""}`}>
          <span className="live__dot" aria-hidden="true" />
          {live ? "实时同步" : "轮询模式"}
        </span>
      </header>

      <div className="jobs__body">
        {error ? (
          <div className="notice notice--error jobs__error" role="alert">
            <AlertIcon width={16} height={16} />
            <span>{error}</span>
          </div>
        ) : null}

        {jobs.length === 0 ? (
          <div className="jobs-empty">
            <span className="jobs-empty__mark">QUEUE / 00</span>
            <p>还没有下载。解析一个链接，进度就会出现在这里。</p>
            <span>在左侧粘贴链接、选择格式后，任务会出现在这里，并实时显示下载速度与剩余时间。</span>
          </div>
        ) : (
          <ul className="job-list">
            {jobs.map((job, index) => (
              <JobRow
                key={job.id}
                job={job}
                index={index}
                platforms={platforms}
                pending={pending}
                confirming={confirmDeleteId === job.id}
                onCancel={() => onCancel(job.id)}
                onRetry={() => onRetry(job.id)}
                onDelete={() => onDelete(job.id)}
              />
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

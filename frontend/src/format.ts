/** 展示层格式化与状态文案。 */

const SIZE_UNITS = ["B", "KB", "MB", "GB"];

export function formatBytes(bytes?: number | null): string | null {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes <= 0) return null;
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < SIZE_UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 100 || unit === 0 ? Math.round(value) : value.toFixed(1)} ${SIZE_UNITS[unit]}`;
}

export function formatSpeed(bytesPerSecond?: number | null): string | null {
  const size = formatBytes(bytesPerSecond);
  return size ? `${size}/s` : null;
}

export function formatDuration(seconds?: number | null): string | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return null;
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

export function formatEta(seconds?: number | null): string | null {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds <= 0) return null;
  if (seconds < 60) return `约 ${Math.ceil(seconds)} 秒`;
  if (seconds < 3600) return `约 ${Math.ceil(seconds / 60)} 分钟`;
  return `约 ${(seconds / 3600).toFixed(1)} 小时`;
}

export function formatExpiry(iso?: string | null): string | null {
  if (!iso) return null;
  const target = new Date(iso).getTime();
  if (Number.isNaN(target)) return null;
  const hours = Math.max(0, Math.round((target - Date.now()) / 3_600_000));
  return hours <= 0 ? "即将清理" : `${hours} 小时内有效`;
}

const JOB_LABELS: Record<string, string> = {
  queued: "排队中",
  downloading: "下载中",
  postprocessing: "合并 / 转码中",
  cancelling: "正在取消",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

const ANALYSIS_LABELS: Record<string, string> = {
  queued: "排队中",
  extracting: "解析中",
  succeeded: "解析完成",
  failed: "解析失败",
};

export function jobStatusLabel(status: string): string {
  return JOB_LABELS[status] ?? status;
}

export function analysisStatusLabel(status: string): string {
  return ANALYSIS_LABELS[status] ?? status;
}

export function isJobActive(status: JobStatusLike): boolean {
  return status === "queued" || status === "downloading" || status === "postprocessing" || status === "cancelling";
}

type JobStatusLike = string;

export function detectPlatform(url: string, platforms: { id: string; hosts: string[] }[]): string | null {
  const text = url.trim();
  if (!text) return null;
  let host: string;
  try {
    host = new URL(text).hostname.toLowerCase();
  } catch {
    return null;
  }
  for (const platform of platforms) {
    for (const candidate of platform.hosts) {
      if (host === candidate || host.endsWith(`.${candidate}`)) {
        return platform.id;
      }
    }
  }
  return null;
}

export function jobProgressPercent(progress: { downloaded_bytes?: number | null; total_bytes?: number | null } | null): number | null {
  if (!progress) return null;
  const { downloaded_bytes: done, total_bytes: total } = progress;
  if (typeof done !== "number" || typeof total !== "number" || total <= 0) return null;
  return Math.max(0, Math.min(100, (done / total) * 100));
}

export type StatusTone = "queued" | "active" | "success" | "danger" | "muted";

export function jobStatusTone(status: string): StatusTone {
  switch (status) {
    case "downloading":
    case "postprocessing":
    case "extracting":
      return "active";
    case "succeeded":
      return "success";
    case "failed":
      return "danger";
    case "cancelled":
      return "muted";
    default:
      return "queued";
  }
}

export function platformLabel(id: string, platforms: { id: string; label: string }[]): string {
  return platforms.find((item) => item.id === id)?.label ?? id;
}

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

/** 播放量/点赞这类大数字，转成「12.3 万」。 */
export function formatCount(value?: number | null): string | null {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return null;
  if (value < 10_000) return String(Math.round(value));
  if (value < 100_000_000) {
    const wan = value / 10_000;
    return `${wan >= 100 ? Math.round(wan) : wan.toFixed(1)} 万`;
  }
  return `${(value / 100_000_000).toFixed(1)} 亿`;
}

/** 把 ISO 日期转成「2026-12-03」这种中文习惯的短写法。 */
export function formatDate(iso?: string | null): string | null {
  if (!iso) return null;
  // 纯日期串按日历日直接返回，避免被时区偏移到前一天。
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  const y = parsed.getFullYear();
  const m = String(parsed.getMonth() + 1).padStart(2, "0");
  const d = String(parsed.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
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

const URL_TRAILING_PUNCT_RE = /[.,;:!?'"`)\]<>]+$/;

/**
 * 从「分享 → 复制链接」带出来的整段文案里取出第一条 http(s) 链接。
 * 文案里的中文、全角标点、表情和空格一律当作链接结束符。
 */
export function extractShareUrl(input: string): string | null {
  const text = input.trim();
  if (!text) return null;
  const match = /https?:\/\//i.exec(text);
  // 纯 ASCII 的输入不猜，交给原有的 URL 解析去判断
  if (!match || !/[^\x00-\x7f]/.test(text)) return null;
  let end = match.index;
  while (end < text.length) {
    const code = text.charCodeAt(end);
    if (code <= 32 || code >= 127) break;
    end += 1;
  }
  const candidate = text.slice(match.index, end).replace(URL_TRAILING_PUNCT_RE, "");
  return candidate.length > match[0].length ? candidate : null;
}

export function detectPlatform(url: string, platforms: { id: string; hosts: string[] }[]): string | null {
  const text = extractShareUrl(url) ?? url.trim();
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

/** 与后端 REST/SSE 接口的类型化封装。所有请求均带同源会话 Cookie。 */

export interface Platform {
  id: string;
  label: string;
  hint: string;
  hosts: string[];
}

export interface HealthCheck {
  id: string;
  label: string;
  ok: boolean;
  detail: string;
}

export interface Health {
  status: "ok" | "degraded";
  checks: HealthCheck[];
  limits: {
    max_bytes: number;
    queue_limit: number;
    download_concurrency: number;
    analyze_concurrency: number;
    analyze_timeout: number;
    job_timeout: number;
    retention_hours: number;
  };
  proxy_configured: boolean;
  full_disk_free: number;
}

export interface MediaOption {
  id: string;
  kind: "video" | "audio";
  label: string;
  height: number | null;
  ext: string;
  approx_size: number | null;
  note: string | null;
}

export interface ApiFailure {
  code: string;
  message: string;
  retryable: boolean;
}

export interface AnalysisMeta {
  thumbnail_url: string | null;
  description: string | null;
  view_count: number | null;
  like_count: number | null;
  comment_count: number | null;
  upload_date: string | null;
  tags: string[];
  channel: string | null;
  webpage_url: string | null;
}

export interface Analysis {
  id: string;
  url: string;
  platform: string;
  status: "queued" | "extracting" | "succeeded" | "failed";
  title: string | null;
  uploader: string | null;
  duration_seconds: number | null;
  extractor: string | null;
  options: MediaOption[];
  meta: AnalysisMeta;
  error: ApiFailure | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface Progress {
  phase?: "downloading" | "postprocessing";
  downloaded_bytes?: number | null;
  total_bytes?: number | null;
  speed_bps?: number | null;
  eta_seconds?: number | null;
  fragment_index?: number | null;
  fragment_count?: number | null;
  processor?: string | null;
}

export interface Artifact {
  retained?: boolean;
  id: string;
  filename: string;
  size: number | null;
  mime: string | null;
  sha256: string | null;
  duration_seconds: number | null;
  expires_at: string | null;
  download_url: string;
}

export type JobStatus =
  | "queued"
  | "downloading"
  | "postprocessing"
  | "cancelling"
  | "succeeded"
  | "failed"
  | "cancelled";

export interface Job {
  id: string;
  analysis_id: string;
  platform: string;
  title: string | null;
  status: JobStatus;
  option: Partial<MediaOption>;
  progress: Progress | null;
  artifact: Artifact | null;
  error: ApiFailure | null;
  created_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string | null;
}

export class ApiError extends Error {
  readonly code: string;
  readonly retryable: boolean;
  readonly status: number;
  readonly requestId: string | null;

  constructor(code: string, message: string, retryable: boolean, status: number, requestId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.retryable = retryable;
    this.status = status;
    this.requestId = requestId;
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      credentials: "same-origin",
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
      ...init,
    });
  } catch {
    throw new ApiError("network_error", "无法连接本机服务，请确认后端仍在运行。", true, 0);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const body = payload as { error?: ApiFailure; request_id?: string } | null;
    throw new ApiError(
      body?.error?.code ?? "http_error",
      body?.error?.message ?? `请求失败（HTTP ${response.status}）`,
      body?.error?.retryable ?? false,
      response.status,
      body?.request_id ?? null,
    );
  }

  return payload as T;
}

export function getHealth(): Promise<Health> {
  return request<Health>("/api/health");
}

export async function getPlatforms(): Promise<Platform[]> {
  const data = await request<{ items: Platform[] }>("/api/platforms");
  return data.items;
}

export async function listJobs(limit = 50): Promise<Job[]> {
  const data = await request<{ items: Job[] }>(`/api/jobs?limit=${limit}`);
  return data.items;
}

export function createAnalysis(url: string): Promise<Analysis> {
  return request<Analysis>("/api/analyses", {
    method: "POST",
    body: JSON.stringify({ url }),
  });
}

export function getAnalysis(id: string): Promise<Analysis> {
  return request<Analysis>(`/api/analyses/${encodeURIComponent(id)}`);
}

export function createJob(analysisId: string, optionId: string): Promise<Job> {
  return request<Job>("/api/jobs", {
    method: "POST",
    body: JSON.stringify({ analysis_id: analysisId, option_id: optionId }),
  });
}

export function cancelJob(id: string): Promise<Job> {
  return request<Job>(`/api/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
}

export function retryJob(id: string): Promise<Job> {
  return request<Job>(`/api/jobs/${encodeURIComponent(id)}/retry`, { method: "POST" });
}

export function deleteJob(id: string): Promise<void> {
  return request<void>(`/api/jobs/${encodeURIComponent(id)}`, { method: "DELETE" });
}

import { request } from "./api";
import type { ApiFailure } from "./api";

export interface Segment {
  id: string;
  text: string;
  start_seconds: number | null;
  end_seconds: number | null;
  alignment: "aligned" | "unaligned";
  coverage: number;
}
export interface SourceItem {
  title: string;
  source_segment_ids: string[];
  start_seconds: number | null;
  end_seconds: number | null;
}
export interface Notes {
  overview: string;
  chapters: (SourceItem & { summary: string })[];
  knowledge_points: (SourceItem & { explanation: string; type: string })[];
  limitations: string[];
}
export interface Summary {
  transcript_source?: TranscriptSource;
  id: string;
  artifact_id: string;
  title: string;
  source_url: string | null;
  duration_seconds: number;
  elapsed_seconds: number;
  model: string;
  status: string;
  result: Notes | null;
  progress: { completed?: number; total?: number };
  error: ApiFailure | null;
  created_at: string;
  updated_at: string;
  media_available: boolean;
  video_available: boolean;
  media?: MediaInfo;
  usage: {
    requests?: number;
    reserved_yuan?: number;
    audio_seconds?: number;
    input_tokens?: number;
    output_tokens?: number;
    unknown_requests?: number;
  };
}
export interface MediaInfo {
  retained: boolean;
  kind: "video" | "audio" | "missing";
  video_available: boolean;
  audio_available: boolean;
  codecs: string[];
  compatibility: {
    status:
      | "idle"
      | "queued"
      | "processing"
      | "cancelling"
      | "ready"
      | "failed";
    percent: number;
    message?: string;
  };
  candidates: { artifact_id: string; filename: string }[];
}
export const getMediaStatus = (id: string) =>
  request<MediaInfo>(`/api/summaries/${encodeURIComponent(id)}/media/status`);
export const prepareVideo = (id: string, retry = false) =>
  request<MediaInfo["compatibility"]>(
    `/api/summaries/${encodeURIComponent(id)}/media/compatible?retry=${retry}`,
    { method: "POST" },
  );
export const cancelVideo = (id: string) =>
  request<MediaInfo["compatibility"]>(
    `/api/summaries/${encodeURIComponent(id)}/media/compatible/cancel`,
    { method: "POST" },
  );
export const unlinkMedia = (id: string) =>
  request<Summary>(`/api/summaries/${encodeURIComponent(id)}/media/unlink`, {
    method: "POST",
  });
export const linkMedia = (id: string, artifactId: string) =>
  request<Summary>(`/api/summaries/${encodeURIComponent(id)}/media/link`, {
    method: "POST",
    body: JSON.stringify({ artifact_id: artifactId }),
  });
export interface Quota {
  limited: boolean;
  limit: number;
  used: number;
  remaining: number | null;
  date: string;
}
export interface AIStatus {
  configured: boolean;
  alignment_ready: boolean;
  model: string;
  detail: string;
  budget_yuan: number;
  quota?: Quota;
  /** 公网试用期：总结功能要求先登录。 */
  requires_login?: boolean;
  /** 当前浏览器是否已登录账号。 */
  signed_in?: boolean;
}
export interface Preview {
  transcript_source?: TranscriptSource;
  requires_alignment?: boolean;
  preview_id: string;
  artifact_id: string;
  title: string;
  duration_seconds: number;
  estimated_asr_yuan: number;
  budget_yuan: number;
}
export interface TranscriptSource {
  kind: "asr" | "subtitle";
  label?: string;
  language?: string;
  subtitle_type?: "manual" | "automatic" | "unknown";
  fallback_reason?: string;
}
export const aiStatus = () => request<AIStatus>("/api/ai/status");
export const listSummaries = (cursor = "") =>
  request<{ items: Summary[]; next_cursor: string | null }>(
    `/api/summaries?cursor=${encodeURIComponent(cursor)}`,
  );
export const getSummary = (id: string) =>
  request<Summary>(`/api/summaries/${encodeURIComponent(id)}`);
export const previewSummary = (artifactId: string) =>
  request<Preview>("/api/summary-previews", {
    method: "POST",
    body: JSON.stringify({ artifact_id: artifactId }),
  });
export const startSummary = (previewId: string) =>
  request<Summary>("/api/summaries", {
    method: "POST",
    body: JSON.stringify({
      preview_id: previewId,
      cloud_processing_confirmed: true,
    }),
  });
export const summaryAction = (
  id: string,
  action: "cancel" | "retry" | "delete",
) =>
  request<Summary | undefined>(
    `/api/summaries/${encodeURIComponent(id)}${action === "delete" ? "" : "/" + action}`,
    { method: action === "delete" ? "DELETE" : "POST" },
  );
export const getTranscript = (
  id: string,
  offset = 0,
  search = "",
  segmentId = "",
  atSeconds?: number,
) =>
  request<{ items: Segment[]; total: number; next_offset: number | null }>(
    `/api/summaries/${encodeURIComponent(id)}/transcript?offset=${offset}&limit=200&search=${encodeURIComponent(search)}&segment_id=${encodeURIComponent(segmentId)}${atSeconds === undefined ? "" : `&at_seconds=${atSeconds}`}`,
  );
export const summaryActive = (status: string) =>
  !["succeeded", "failed", "cancelled"].includes(status);
export const stageLabel = (status: string) =>
  ({
    queued: "等待处理",
    preparing: "准备学习资料",
    transcribing: "云端转写",
    aligning: "逐句对齐",
    summarizing: "生成笔记",
    validating: "核对来源",
    succeeded: "已完成",
    failed: "处理失败",
    cancelling: "正在取消",
    cancelled: "已取消",
  })[status] ?? status;

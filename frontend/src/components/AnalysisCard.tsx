import { useEffect, useMemo, useState } from "react";
import type { Analysis, MediaOption, Platform } from "../api";
import {
  analysisStatusLabel,
  formatBytes,
  formatCount,
  formatDate,
  formatDuration,
  jobStatusTone,
  platformLabel,
} from "../format";
import {
  AlertIcon,
  AudioIcon,
  CheckIcon,
  DownloadIcon,
  RetryIcon,
  VideoIcon,
} from "../icons";
import { Badge } from "./Badge";

interface AnalysisCardProps {
  analysis: Analysis;
  platforms: Platform[];
  selectedOptionId: string | null;
  starting: boolean;
  queued: boolean;
  startError: string | null;
  onSelect: (optionId: string) => void;
  onStart: () => void;
  onRetry: () => void;
}

function OptionTile({
  option,
  selected,
  onSelect,
}: {
  option: MediaOption;
  selected: boolean;
  onSelect: () => void;
}) {
  const size = formatBytes(option.approx_size);
  const meta = [option.ext.toUpperCase(), size ? `约 ${size}` : null]
    .filter(Boolean)
    .join(" · ");
  return (
    <button
      type="button"
      className={`option${selected ? " is-selected" : ""}`}
      aria-pressed={selected}
      title={option.note ?? undefined}
      onClick={onSelect}
    >
      <span className="option__glyph" aria-hidden="true">
        {option.kind === "video" ? (
          <VideoIcon width={20} height={20} />
        ) : (
          <AudioIcon width={20} height={20} />
        )}
      </span>
      <span className="option__body">
        <span className="option__label">{option.label}</span>
        <span className="option__meta">{meta}</span>
      </span>
      <span className="option__check" aria-hidden="true">
        {selected ? <CheckIcon width={16} height={16} /> : null}
      </span>
    </button>
  );
}

export function AnalysisCard({
  analysis,
  platforms,
  selectedOptionId,
  starting,
  queued,
  startError,
  onSelect,
  onStart,
  onRetry,
}: AnalysisCardProps) {
  const videoOptions = useMemo(
    () => analysis.options.filter((option) => option.kind === "video"),
    [analysis.options],
  );
  const audioOptions = useMemo(
    () => analysis.options.filter((option) => option.kind === "audio"),
    [analysis.options],
  );
  const selected =
    analysis.options.find((option) => option.id === selectedOptionId) ?? null;
  const pending =
    analysis.status === "queued" || analysis.status === "extracting";
  const duration = formatDuration(analysis.duration_seconds);
  const summarySize = formatBytes(selected?.approx_size);
  const [kind, setKind] = useState<"video" | "audio">("video");
  const [showAll, setShowAll] = useState(false);
  const [thumbFailed, setThumbFailed] = useState(false);
  const [thumbAttempt, setThumbAttempt] = useState(0);
  const [descOpen, setDescOpen] = useState(false);
  useEffect(() => {
    setKind(videoOptions.length ? "video" : "audio");
    setShowAll(false);
  }, [analysis.id, videoOptions.length]);
  useEffect(() => {
    setThumbFailed(false);
    setThumbAttempt(0);
    setDescOpen(false);
  }, [analysis.id, analysis.meta?.thumbnail_url]);

  const meta = analysis.meta;
  const thumb = meta?.thumbnail_url ?? null;
  const thumbSrc = thumb && thumbAttempt
    ? `${thumb}${thumb.includes("?") ? "&" : "?"}retry=${thumbAttempt}`
    : thumb;
  const stats = [
    meta?.view_count != null ? `播放 ${formatCount(meta.view_count)}` : null,
    meta?.like_count != null ? `点赞 ${formatCount(meta.like_count)}` : null,
    meta?.comment_count != null ? `评论 ${formatCount(meta.comment_count)}` : null,
    meta?.upload_date ? `发布于 ${formatDate(meta.upload_date)}` : null,
  ].filter(Boolean) as string[];
  const rawDescription = meta?.description?.trim() ?? "";
  // 源站常把空简介写成 "-" 或几个标点，这类占位不值得占一张卡片。
  const description = /^[\s\-—–_.·、,，。]*$/.test(rawDescription)
    ? null
    : rawDescription;
  const tags = meta?.tags ?? [];
  const visibleVideoOptions =
    showAll || videoOptions.length <= 4
      ? videoOptions
      : videoOptions.filter((o, i) => i < 3 || o.id === selectedOptionId);

  return (
    <section
      className="panel analysis"
      aria-labelledby="analysis-title"
      aria-live="polite"
    >
      <div className="analysis__head">
        {thumb && !thumbFailed ? (
          <div className="analysis__thumb">
            <img
              key={thumbSrc}
              src={thumbSrc ?? undefined}
              alt={`${analysis.title || "视频"}的封面`}
              loading="eager"
              fetchPriority="high"
              decoding="async"
              width={480}
              height={270}
              onError={() => setThumbFailed(true)}
            />
          </div>
        ) : !pending && analysis.status === "succeeded" ? (
          <div className="analysis__thumb" role="status">
            {thumb ? (
              <button
                type="button"
                className="btn btn--quiet btn--small"
                onClick={() => {
                  setThumbAttempt((attempt) => attempt + 1);
                  setThumbFailed(false);
                }}
              >
                封面加载失败，点击重试
              </button>
            ) : <span>源站未提供封面</span>}
          </div>
        ) : null}
        <div className="analysis__headline">
          <p className="eyebrow eyebrow--small">
            解析结果 · {platformLabel(analysis.platform, platforms)}
          </p>
          <h2 className="analysis__title" id="analysis-title">
            {pending ? "正在读取视频信息…" : analysis.title || "未命名视频"}
          </h2>
          {!pending && analysis.status === "succeeded" ? (
            <div className="meta-line">
              {analysis.uploader ? <span>{analysis.uploader}</span> : null}
              {duration ? <span>{duration}</span> : null}
              {analysis.extractor ? <span>{analysis.extractor}</span> : null}
              <span>{analysis.options.length} 个可用格式</span>
            </div>
          ) : null}
        </div>
        <Badge tone={jobStatusTone(analysis.status)} pulse={pending}>
          {analysisStatusLabel(analysis.status)}
        </Badge>
      </div>

      {!pending && analysis.status === "succeeded" ? (
        <div className="analysis__extra">
          {stats.length > 0 ? (
            <p className="analysis__stats">
              {stats.map((item) => (
                <span key={item}>{item}</span>
              ))}
            </p>
          ) : null}
          {description ? (
            <div className={`analysis__desc${descOpen ? " is-open" : ""}`}>
              <p style={{ whiteSpace: "pre-wrap" }}>{description}</p>
              {description.length > 90 ? (
                <button
                  type="button"
                  className="btn btn--quiet btn--small analysis__desc-toggle"
                  aria-expanded={descOpen}
                  onClick={() => setDescOpen((v) => !v)}
                >
                  {descOpen ? "收起简介" : "展开简介"}
                </button>
              ) : null}
            </div>
          ) : <p className="field-note">源站未提供简介</p>}
          {tags.length > 0 ? (
            <div className="analysis__tags">
              {tags.map((tag) => (
                <span key={tag} className="chip chip--tag">
                  {tag}
                </span>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {pending ? (
        <div className="skeleton" aria-hidden="true">
          <span style={{ width: "72%" }} />
          <span style={{ width: "44%" }} />
          <span style={{ width: "90%", height: 46 }} />
          <span style={{ width: "64%" }} />
        </div>
      ) : null}

      {analysis.status === "failed" ? (
        <div className="analysis__failure">
          <div className="notice notice--error" role="alert">
            <AlertIcon width={16} height={16} />
            <span>{analysis.error?.message ?? "解析失败，请稍后重试。"}</span>
          </div>
          <button
            type="button"
            className="btn btn--ghost btn--small"
            onClick={onRetry}
          >
            <RetryIcon width={14} height={14} />
            重新解析
          </button>
        </div>
      ) : null}

      {analysis.status === "succeeded" ? (
        analysis.options.length === 0 ? (
          <div className="notice notice--error" role="alert">
            <AlertIcon width={16} height={16} />
            <span>
              源站没有返回可下载的格式，可能需要在浏览器中正常播放一次后再试。
            </span>
          </div>
        ) : (
          <>
            <div className="section-label">
              <span>选择保存格式</span>
              <small>只列出源站真实提供的画质</small>
            </div>

            <div className="format-tabs" aria-label="格式分类">
              {videoOptions.length > 0 && (
                <button
                  type="button"
                  className="btn btn--small btn--ghost"
                  aria-pressed={kind === "video"}
                  onClick={() => {
                    setKind("video");
                    if (selected?.kind !== "video")
                      onSelect(videoOptions[0].id);
                  }}
                >
                  视频
                </button>
              )}
              {audioOptions.length > 0 && (
                <button
                  type="button"
                  className="btn btn--small btn--ghost"
                  aria-pressed={kind === "audio"}
                  onClick={() => {
                    setKind("audio");
                    if (selected?.kind !== "audio")
                      onSelect(audioOptions[0].id);
                  }}
                >
                  仅音频
                </button>
              )}
            </div>
            {videoOptions.length > 0 && kind === "video" ? (
              <>
                <p className="group-label">视频 · MP4</p>
                <div className="option-grid">
                  {visibleVideoOptions.map((option) => (
                    <OptionTile
                      key={option.id}
                      option={option}
                      selected={option.id === selectedOptionId}
                      onSelect={() => onSelect(option.id)}
                    />
                  ))}
                </div>
                {videoOptions.length > 4 && (
                  <button
                    type="button"
                    className="btn btn--quiet btn--small"
                    aria-expanded={showAll}
                    onClick={() => setShowAll((v) => !v)}
                  >
                    {showAll
                      ? "收起格式"
                      : `更多格式（${videoOptions.length}）`}
                  </button>
                )}
              </>
            ) : null}

            {audioOptions.length > 0 && kind === "audio" ? (
              <>
                <p className="group-label">仅音频</p>
                <div className="option-grid">
                  {audioOptions.map((option) => (
                    <OptionTile
                      key={option.id}
                      option={option}
                      selected={option.id === selectedOptionId}
                      onSelect={() => onSelect(option.id)}
                    />
                  ))}
                </div>
              </>
            ) : null}

            {selected?.note ? (
              <p className="field-note">{selected.note}</p>
            ) : null}

            <div className="start-row">
              <div className="start-row__summary">
                <span className="summary__label">将保存为</span>
                <span className="summary__value">
                  {selected ? (
                    <>
                      {selected.label} <em>· {selected.ext.toUpperCase()}</em>
                      {summarySize ? <em> · 约 {summarySize}</em> : null}
                    </>
                  ) : (
                    "请选择一个格式"
                  )}
                </span>
              </div>
              <button
                type="button"
                className="btn btn--primary"
                onClick={onStart}
                disabled={!selected || starting}
              >
                {starting ? "正在加入…" : "开始下载"}
                {starting ? null : <DownloadIcon width={16} height={16} />}
              </button>
            </div>

            {startError ? (
              <div
                className="notice notice--error analysis__start-error"
                role="alert"
              >
                <AlertIcon width={16} height={16} />
                <span>{startError}</span>
              </div>
            ) : null}

            {queued ? (
              <p className="queued-note">
                <CheckIcon width={15} height={15} />
                已加入下载列表，进度会在右侧实时更新。
              </p>
            ) : null}
          </>
        )
      ) : null}
    </section>
  );
}

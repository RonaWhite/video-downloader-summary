import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { cancelVideo, getMediaStatus, prepareVideo } from "../summaryApi";
import type { Summary } from "../summaryApi";

export interface PlayerHandle {
  seek: (seconds: number) => void;
  pause: () => void;
}

export const MediaPlayer = forwardRef<
  PlayerHandle,
  { summary: Summary; onTime: (time: number) => void }
>(function MediaPlayer({ summary, onTime }, ref) {
  const [info, setInfo] = useState(summary.media);
  const [mode, setMode] = useState<"video" | "compatible" | "audio">(
    summary.video_available ? "video" : "audio",
  );
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [collapsed, setCollapsed] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [optionsOpen, setOptionsOpen] = useState(() => window.innerWidth > 900);
  const element = useRef<HTMLMediaElement | null>(null);
  const desired = useRef(0);
  const resume = useRef(false);
  const lastSaved = useRef(0);
  const automatic = useRef(false);
  const alive = useRef(true);
  const attachMedia = useCallback((node: HTMLMediaElement | null) => {
    if (element.current && element.current !== node) element.current.pause();
    element.current = node;
  }, []);
  useEffect(() => {
    const resize = () => setOptionsOpen(window.innerWidth > 900);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    alive.current = true;
    try {
      desired.current = Number(
        sessionStorage.getItem(`clipsave-play-${summary.id}`) || 0,
      );
    } catch {
      /* private storage */
    }
    return () => {
      alive.current = false;
      element.current?.pause();
    };
  }, [summary.id]);
  useEffect(() => {
    if (summary.media) setInfo(summary.media);
  }, [summary.media]);
  useEffect(() => {
    if (
      !info ||
      ["queued", "processing", "cancelling"].includes(
        info.compatibility.status,
      ) ||
      !["succeeded", "failed", "cancelled"].includes(summary.status)
    ) {
      let stopped = false;
      const timer = window.setInterval(() => {
        void getMediaStatus(summary.id)
          .then((value) => {
            if (!stopped) setInfo(value);
          })
          .catch(() => {});
      }, 1500);
      return () => {
        stopped = true;
        window.clearInterval(timer);
      };
    }
  }, [info?.compatibility.status, summary.id, summary.status, info]);
  const videoAvailable = info?.video_available ?? summary.video_available;
  const audioAvailable = info?.audio_available ?? summary.media_available;
  const compatible = info?.compatibility;
  const converting =
    preparing ||
    ["queued", "processing", "cancelling"].includes(compatible?.status ?? "");
  const actuallyVideo = mode !== "audio" && videoAvailable;
  useImperativeHandle(
    ref,
    () => ({
      seek(seconds) {
        desired.current = seconds;
        resume.current = true;
        const media = element.current;
        if (media && media.readyState >= 1) {
          media.currentTime = Math.min(
            seconds,
            Math.max(0, media.duration - 0.05),
          );
          void media.play().catch(() => {});
        }
      },
      pause() {
        element.current?.pause();
        resume.current = false;
      },
    }),
    [],
  );
  function switchMode(next: typeof mode) {
    const media = element.current;
    if (media) {
      desired.current = media.currentTime;
      resume.current = !media.paused;
      media.pause();
    }
    setMode(next);
    setError("");
    setRetry((n) => n + 1);
  }
  async function prepare() {
    if (converting) return;
    automatic.current = true;
    setPreparing(true);
    setError("");
    try {
      const status = await prepareVideo(
        summary.id,
        compatible?.status === "failed",
      );
      const latest = await getMediaStatus(summary.id);
      if (!alive.current) return;
      setInfo(latest);
      if (status.status === "ready") switchMode("compatible");
    } catch (e) {
      if (alive.current)
        setError(e instanceof Error ? e.message : "无法准备视频预览");
    } finally {
      if (alive.current) setPreparing(false);
    }
  }
  useEffect(() => {
    if (
      compatible?.status === "ready" &&
      automatic.current &&
      mode === "video"
    ) {
      automatic.current = false;
      switchMode("compatible");
    }
  }, [compatible?.status, mode]);
  function failed() {
    const code = element.current?.error?.code;
    setError(
      code === 2
        ? "视频或音频加载中断，请重试。"
        : "当前媒体未能播放。可重试原文件、准备兼容视频或改用音频。",
    );
    if (
      actuallyVideo &&
      mode === "video" &&
      (code === 3 || code === 4) &&
      !automatic.current
    ) {
      automatic.current = true;
      void prepare();
    }
  }
  const src = `/api/summaries/${summary.id}/media?kind=${actuallyVideo ? mode : "audio"}&v=${retry}`;
  const common = {
    controls: true,
    preload: "metadata",
    src,
    ref: attachMedia,
    onLoadedMetadata: () => {
      const media = element.current;
      if (!media) return;
      media.playbackRate = speed;
      if (Number.isFinite(desired.current))
        media.currentTime = Math.min(
          desired.current,
          Math.max(0, media.duration - 0.05),
        );
      if (resume.current) void media.play().catch(() => {});
    },
    onTimeUpdate: () => {
      const time = element.current?.currentTime ?? 0;
      onTime(time);
      if (Math.abs(time - lastSaved.current) > 2) {
        lastSaved.current = time;
        try {
          sessionStorage.setItem(`clipsave-play-${summary.id}`, String(time));
        } catch {
          /* private storage */
        }
      }
    },
    onError: failed,
  };
  return (
    <div className={`media-player ${collapsed ? "is-collapsed" : ""}`}>
      <div className="media-player__label">
        <span>
          {actuallyVideo
            ? mode === "compatible"
              ? "兼容视频预览"
              : "回看原视频"
            : "回听讲解"}
        </span>
        {actuallyVideo && (
          <button
            className="btn btn--quiet btn--small media-collapse"
            onClick={() => setCollapsed((v) => !v)}
          >
            {collapsed ? "展开画面" : "收起画面"}
          </button>
        )}
      </div>
      {actuallyVideo ? (
        <video {...common} playsInline aria-label="学习视频播放器" />
      ) : audioAvailable ? (
        <audio {...common} aria-label="学习音频播放器" />
      ) : (
        <p className="learning-empty">
          {info?.retained === false
            ? "媒体关联已移除，笔记和转录仍保留。"
            : "原媒体不可用或已被清理，笔记和转录仍可阅读。"}
        </p>
      )}
      {info?.kind === "audio" && (
        <p className="field-note">
          这份笔记基于仅含音轨的文件生成，原文件没有视频画面。
        </p>
      )}
      {converting && (
        <div className="media-processing" role="status">
          {compatible?.status === "cancelling"
            ? "正在取消兼容处理"
            : compatible?.status === "queued"
              ? "等待本地兼容处理"
              : "正在准备兼容视频"}{" "}
          · {compatible?.percent ?? 0}%<span>仅在本机处理，无 AI 调用费用</span>
          <button
            className="btn btn--small btn--quiet"
            disabled={compatible?.status === "cancelling" || preparing}
            onClick={() => {
              automatic.current = false;
              void cancelVideo(summary.id)
                .then(() => getMediaStatus(summary.id))
                .then((value) => {
                  if (alive.current) setInfo(value);
                })
                .catch((e) =>
                  setError(e instanceof Error ? e.message : "取消失败"),
                );
            }}
          >
            取消兼容处理
          </button>
        </div>
      )}
      {(error || compatible?.status === "failed") && (
        <p className="notice notice--error" role="alert">
          {error || compatible?.message}
        </p>
      )}
      <details
        className="media-options"
        open={optionsOpen}
        onToggle={(e) => setOptionsOpen(e.currentTarget.open)}
      >
        <summary>播放选项与倍速</summary>
        <div className="media-actions">
          {videoAvailable && (
            <>
              <button
                className="btn btn--small btn--ghost"
                onClick={() => switchMode("video")}
              >
                {mode === "video" ? "重试原视频" : "播放原视频"}
              </button>
              {compatible?.status === "ready" ? (
                <button
                  className="btn btn--small btn--ghost"
                  onClick={() => switchMode("compatible")}
                >
                  播放兼容版
                </button>
              ) : (
                <button
                  className="btn btn--small btn--ghost"
                  disabled={converting}
                  onClick={() => void prepare()}
                >
                  {compatible?.status === "failed"
                    ? "重试兼容处理"
                    : "准备兼容视频"}
                </button>
              )}
              {audioAvailable && mode !== "audio" && (
                <button
                  className="btn btn--small btn--quiet"
                  onClick={() => switchMode("audio")}
                >
                  音频回听
                </button>
              )}
            </>
          )}
          {!videoAvailable && audioAvailable && (
            <button
              className="btn btn--small btn--ghost"
              onClick={() => switchMode("audio")}
            >
              重试音频
            </button>
          )}
          {(audioAvailable || videoAvailable) && (
            <label className="playback-speed">
              倍速{" "}
              <select
                value={speed}
                onChange={(e) => {
                  const value = Number(e.target.value);
                  setSpeed(value);
                  if (element.current) element.current.playbackRate = value;
                }}
                aria-label="播放倍速"
              >
                {[0.75, 1, 1.25, 1.5, 2].map((n) => (
                  <option key={n} value={n}>
                    {n}×
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      </details>
    </div>
  );
});

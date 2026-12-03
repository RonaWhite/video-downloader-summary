import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Summary, Segment, SourceItem } from "../summaryApi";
import {
  getSummary,
  getTranscript,
  listSummaries,
  summaryAction,
  summaryActive,
  stageLabel,
  unlinkMedia,
  linkMedia,
} from "../summaryApi";
import { formatDuration } from "../format";
import { groupKnowledge } from "../notes";
import { MediaPlayer } from "./MediaPlayer";
import type { PlayerHandle } from "./MediaPlayer";

// markmap 自带 katex / prismjs / d3，体积接近 700 kB；只在真正打开导图时才加载。
const NoteMindmap = lazy(() =>
  import("./NoteMindmap").then((module) => ({ default: module.NoteMindmap })),
);

export function LearningDesk({
  selection,
  onSelect,
  onDownloadSource,
}: {
  selection: string | null;
  onSelect: (id: string | null) => void;
  onDownloadSource: (url: string) => void;
}) {
  const [items, setItems] = useState<Summary[]>([]);
  const [historyCursor, setHistoryCursor] = useState<string | null>(null);
  const olderHistory = useRef(false);
  const [current, setCurrent] = useState<Summary | null>(null);
  const [segments, setSegments] = useState<Segment[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [total, setTotal] = useState(0);
  const [tab, setTab] = useState("notes");
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [focused, setFocused] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmUnlink, setConfirmUnlink] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [pinned, setPinned] = useState(() => {
    try {
      return localStorage.getItem("clipsave-history-pinned") === "true";
    } catch {
      return false;
    }
  });
  const [wide, setWide] = useState(() => window.innerWidth >= 1500);
  const [follow, setFollow] = useState(false);
  const [manual, setManual] = useState(false);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [expandedTitle, setExpandedTitle] = useState(false);
  const [sourceTarget, setSourceTarget] = useState<{
    sid: string;
    id: string;
    seconds: number | null;
  } | null>(null);
  const player = useRef<PlayerHandle>(null);
  const reading = useRef<HTMLDivElement>(null);
  const history = useRef<HTMLElement>(null);
  const historyToggle = useRef<HTMLButtonElement>(null);
  const positions = useRef<Record<string, number>>({});
  const selectionRef = useRef(selection);
  const queryRef = useRef(query);
  const focusedRequest = useRef(0);
  const liveTime = useRef(0);
  selectionRef.current = selection;
  queryRef.current = query;
  const docked = pinned && wide;
  const transcriptCheckpoint =
    current &&
    summaryActive(current.status) &&
    !query &&
    !sourceTarget &&
    !manual &&
    !follow
      ? current.progress.completed
      : undefined;

  useEffect(() => {
    const resize = () => setWide(window.innerWidth >= 1500);
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    if (!historyOpen || docked) return;
    const previous = document.activeElement as HTMLElement | null;
    history.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const keyboard = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setHistoryOpen(false);
        return;
      }
      if (e.key !== "Tab") return;
      const controls = history.current?.querySelectorAll<HTMLElement>(
        "button:not(:disabled), a[href]",
      );
      if (!controls?.length) return;
      const first = controls[0],
        last = controls[controls.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", keyboard);
    return () => {
      document.removeEventListener("keydown", keyboard);
      previous?.focus();
    };
  }, [historyOpen, docked]);

  useEffect(() => {
    let alive = true;
    async function refresh() {
      try {
        const data = await listSummaries();
        if (!alive) return;
        setItems((previous) => {
          const ids = new Set(data.items.map((item) => item.id));
          return [
            ...data.items,
            ...previous.filter((item) => !ids.has(item.id)),
          ];
        });
        if (!olderHistory.current) setHistoryCursor(data.next_cursor);
        if (!selectionRef.current && data.items[0]) onSelect(data.items[0].id);
      } catch (e) {
        if (alive)
          setError(e instanceof Error ? e.message : "无法读取学习历史");
      }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    const stream = new EventSource("/api/events");
    stream.addEventListener("summary.updated", () => void refresh());
    stream.addEventListener("summary.removed", () => void refresh());
    return () => {
      alive = false;
      window.clearInterval(timer);
      stream.close();
    };
  }, [onSelect]);

  useEffect(() => {
    setCurrent(null);
    setSegments([]);
    setFocused(null);
    setPlayingId(null);
    setQuery("");
    setTab("notes");
    setSourceTarget(null);
    setConfirmDelete(false);
    setConfirmUnlink(false);
    setManual(false);
    setExpandedTitle(false);
    liveTime.current = 0;
  }, [selection]);
  useEffect(() => {
    if (!selection) return;
    let alive = true;
    async function refresh() {
      try {
        const s = await getSummary(selection!);
        if (alive) setCurrent(s);
      } catch (e) {
        if (alive) setError(e instanceof Error ? e.message : "读取笔记失败");
      }
    }
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [selection, refreshKey]);
  useEffect(() => {
    if (!selection) return;
    let alive = true;
    const request = ++focusedRequest.current;
    const timer = window.setTimeout(() => {
      const target =
        sourceTarget?.sid === selection && !query ? sourceTarget : null;
      void getTranscript(selection, 0, query, target?.id)
        .then((data) => {
          if (alive && request === focusedRequest.current) {
            setSegments(data.items);
            setTotal(data.total);
            setNext(data.next_offset);
            if (target) {
              setFocused(target.id);
              if (target.seconds !== null) player.current?.seek(target.seconds);
            }
          }
        })
        .catch((e) => {
          if (alive) setError(e instanceof Error ? e.message : "读取原文失败");
        });
    }, 250);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [
    query,
    selection,
    current?.status,
    refreshKey,
    sourceTarget,
    transcriptCheckpoint,
  ]);

  useEffect(() => {
    const pane = reading.current;
    if (!pane || !selection) return;
    const key = `${selection}:${tab}`;
    pane.scrollTop = positions.current[key] ?? 0;
  }, [tab, selection, current?.id]);
  useEffect(() => {
    if (!focused || tab !== "transcript") return;
    const pane = reading.current;
    const line = document.getElementById(`segment-${focused}`);
    if (pane && line)
      pane.scrollTo({
        top:
          pane.scrollTop +
          line.getBoundingClientRect().top -
          pane.getBoundingClientRect().top -
          pane.clientHeight / 2,
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "auto"
          : "smooth",
      });
  }, [focused, segments, tab]);

  async function act(action: "cancel" | "retry" | "delete") {
    if (!current || busy) return;
    const sid = current.id;
    setBusy(true);
    setError(null);
    try {
      if (action === "delete") player.current?.pause();
      const updated = await summaryAction(sid, action);
      if (selectionRef.current !== sid) {
        if (!updated)
          setItems((previous) => previous.filter((item) => item.id !== sid));
        return;
      }
      if (updated) {
        setCurrent(updated);
        setRefreshKey((k) => k + 1);
      } else {
        const remaining = items.filter((x) => x.id !== current.id);
        setItems(remaining);
        setCurrent(null);
        setSegments([]);
        onSelect(remaining[0]?.id ?? null);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败");
    } finally {
      setBusy(false);
      setConfirmDelete(false);
    }
  }
  function seek(seconds: number | null, id?: string) {
    if (id) setFocused(id);
    if (seconds !== null) player.current?.seek(seconds);
  }
  function openSource(item: SourceItem) {
    if (!current) return;
    setQuery("");
    setTab("transcript");
    setSourceTarget({
      sid: current.id,
      id: item.source_segment_ids[0],
      seconds: item.start_seconds,
    });
  }
  function sources(item: SourceItem) {
    return (
      <div className="note-sources">
        {item.start_seconds !== null && (
          <button
            className="btn btn--ghost btn--small"
            onClick={() => seek(item.start_seconds)}
          >
            回看 {formatDuration(item.start_seconds) ?? "0:00"}
          </button>
        )}
        <button
          className="btn btn--quiet btn--small"
          onClick={() => void openSource(item)}
        >
          查看原文依据
        </button>
        <span>{item.source_segment_ids.length} 处原文依据</span>
      </div>
    );
  }
  async function more() {
    if (!current || next === null) return;
    const sid = current.id,
      search = query;
    try {
      const data = await getTranscript(sid, next, search);
      if (selectionRef.current === sid && queryRef.current === search) {
        setSegments((prev) => [
          ...prev,
          ...data.items.filter((s) => !prev.some((p) => p.id === s.id)),
        ]);
        setNext(data.next_offset);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    }
  }
  async function moreHistory() {
    if (!historyCursor) return;
    try {
      const data = await listSummaries(historyCursor);
      olderHistory.current = true;
      setItems((previous) => [
        ...previous,
        ...data.items.filter((item) => !previous.some((p) => p.id === item.id)),
      ]);
      setHistoryCursor(data.next_cursor);
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载历史失败");
    }
  }
  const onTime = useCallback((time: number) => {
    liveTime.current = time;
  }, []);
  useEffect(() => {
    const timer = window.setInterval(() => {
      const time = liveTime.current;
      const active = segments.find(
        (s) =>
          s.start_seconds !== null &&
          s.end_seconds !== null &&
          s.start_seconds <= time &&
          time < s.end_seconds,
      );
      setPlayingId(active?.id ?? null);
      if (active && follow && !manual && tab === "transcript")
        setFocused(active.id);
      if (
        !active &&
        follow &&
        !manual &&
        !query &&
        tab === "transcript" &&
        selection &&
        segments.length &&
        time > (segments.at(-1)?.end_seconds ?? Infinity)
      ) {
        const request = ++focusedRequest.current;
        void getTranscript(selection, 0, "", "", time)
          .then((data) => {
            if (
              request === focusedRequest.current &&
              selectionRef.current === selection
            ) {
              setSegments(data.items);
              setNext(data.next_offset);
              setTotal(data.total);
            }
          })
          .catch(() => {});
      }
    }, 1200);
    return () => window.clearInterval(timer);
  }, [segments, follow, manual, tab, query, selection]);
  async function changeMedia(aid?: string) {
    if (!current || busy) return;
    const sid = current.id;
    player.current?.pause();
    setBusy(true);
    try {
      const updated = aid ? await linkMedia(sid, aid) : await unlinkMedia(sid);
      if (selectionRef.current === sid) {
        setCurrent(updated);
        setRefreshKey((n) => n + 1);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "媒体操作失败");
    } finally {
      setBusy(false);
      setConfirmUnlink(false);
    }
  }
  const result = current?.result;
  const grouped = useMemo(() => groupKnowledge(result ?? null), [result]);
  const historyVisible = docked || historyOpen;
  return (
    <section
      className={`learning learning-workspace ${docked ? "has-pinned-history" : ""}`}
      aria-label="学习笔记工作台"
    >
      <header className="learning-bar">
        <button
          ref={historyToggle}
          className="btn btn--ghost btn--small"
          aria-expanded={historyVisible}
          aria-controls="note-history"
          onClick={() => {
            if (docked) {
              setPinned(false);
              try {
                localStorage.setItem("clipsave-history-pinned", "false");
              } catch {
                /* storage */
              }
            } else setHistoryOpen((v) => !v);
          }}
        >
          我的学习笔记 <span>{items.length}</span>
        </button>
        <span className="learning-bar__title">学习工作台</span>
        {current && (
          <span
            className={`note-status ${current.status === "failed" ? "is-error" : ""}`}
          >
            {stageLabel(current.status)}
          </span>
        )}
        {current && (
          <details className="export-menu">
            <summary className="btn btn--ghost btn--small">导出</summary>
            <div className="export-menu__items">
              {result && (
                <>
                  <a href={`/api/summaries/${current.id}/export?format=md`}>
                    笔记 Markdown
                  </a>
                  <a href={`/api/summaries/${current.id}/export?format=txt`}>
                    笔记 TXT
                  </a>
                </>
              )}
              <a
                href={`/api/summaries/${current.id}/export?kind=transcript&format=txt`}
              >
                原文 TXT
              </a>
              <a
                href={`/api/summaries/${current.id}/export?kind=transcript&format=srt`}
              >
                字幕 SRT
              </a>
              <a
                href={`/api/summaries/${current.id}/export?kind=transcript&format=vtt`}
              >
                字幕 VTT
              </a>
            </div>
          </details>
        )}
      </header>
      {error && (
        <div className="notice notice--error" role="alert">
          {error}
          <button
            className="btn btn--small btn--quiet"
            onClick={() => setError(null)}
          >
            关闭
          </button>
        </div>
      )}
      {historyOpen && !docked && (
        <button
          className="history-backdrop"
          aria-label="关闭笔记列表"
          onClick={() => setHistoryOpen(false)}
          tabIndex={-1}
        />
      )}
      {historyVisible && (
        <aside
          ref={history}
          id="note-history"
          className={`panel learning-history ${docked ? "is-docked" : "is-drawer"}`}
          role={docked ? undefined : "dialog"}
          aria-modal={docked ? undefined : true}
          aria-label="我的学习笔记"
        >
          <div className="history-heading">
            <h2>我的学习笔记</h2>
            <button
              className="btn btn--quiet btn--small"
              onClick={() => {
                setHistoryOpen(false);
                if (docked) {
                  setPinned(false);
                  try {
                    localStorage.setItem("clipsave-history-pinned", "false");
                  } catch {
                    /* storage */
                  }
                }
              }}
            >
              收起
            </button>
          </div>
          {wide && (
            <button
              className="btn btn--quiet btn--small"
              aria-pressed={pinned}
              onClick={() => {
                const value = !pinned;
                setPinned(value);
                setHistoryOpen(false);
                try {
                  localStorage.setItem(
                    "clipsave-history-pinned",
                    String(value),
                  );
                } catch {
                  /* storage */
                }
              }}
            >
              {pinned ? "取消固定" : "固定在左侧"}
            </button>
          )}
          <div className="learning-history-list">
            {!items.length && (
              <p className="learning-empty">
                还没有笔记。先下载视频，再生成学习总结。
              </p>
            )}
            {items.map((s) => (
              <button
                className={`history-item ${selection === s.id ? "is-selected" : ""}`}
                key={s.id}
                onClick={() => {
                  player.current?.pause();
                  onSelect(s.id);
                  setHistoryOpen(false);
                }}
              >
                <strong>{s.title}</strong>
                <span>
                  {stageLabel(s.status)} · {formatDuration(s.duration_seconds)}
                </span>
              </button>
            ))}
            {historyCursor && (
              <button
                className="btn btn--ghost btn--small"
                onClick={() => void moreHistory()}
              >
                加载更早笔记
              </button>
            )}
          </div>
        </aside>
      )}
      {!current ? (
        <div className="panel learning-empty">
          <h2>{selection ? "正在读取笔记…" : "选一份笔记，开始学习。"}</h2>
          <p>下载视频后生成学习总结，或打开“我的学习笔记”。</p>
        </div>
      ) : (
        <div className="learning-stage">
          <aside className="panel learning-media">
            <MediaPlayer
              key={`${current.id}:${current.artifact_id}:${current.media?.retained}`}
              ref={player}
              summary={current}
              onTime={onTime}
            />
            <header
              className={`note-header ${expandedTitle ? "is-expanded" : ""}`}
            >
              <h2 title={current.title}>{current.title}</h2>
              {current.title.length > 40 && (
                <button
                  className="btn btn--quiet btn--small"
                  aria-expanded={expandedTitle}
                  onClick={() => setExpandedTitle((v) => !v)}
                >
                  {expandedTitle ? "收起标题" : "展开标题"}
                </button>
              )}
              <p>
                {formatDuration(current.duration_seconds)} ·{" "}
                {current.media?.kind === "video" ? "本机视频" : "音频学习资料"}
              </p>
            </header>
            {summaryActive(current.status) && (
              <div className="note-progress" role="status">
                <strong>{current.status === "preparing" && current.transcript_source?.kind === "subtitle" ? "读取与校验平台字幕" : stageLabel(current.status)}…</strong>
                <span>
                  {current.progress.total
                    ? `${current.progress.completed ?? 0} / ${current.progress.total}`
                    : "阶段完成后自动更新"}{" "}
                  · 已用时 {formatDuration(current.elapsed_seconds) ?? "0:00"}
                </span>
                <button
                  className="btn btn--small btn--ghost"
                  disabled={busy || current.status === "cancelling"}
                  onClick={() => void act("cancel")}
                >
                  取消任务
                </button>
              </div>
            )}
            {current.error && (
              <div className="notice notice--error" role="alert">
                {current.error.message}
              </div>
            )}
            {["failed", "cancelled"].includes(current.status) && (
              <button
                className="btn btn--small btn--primary"
                disabled={busy}
                onClick={() => void act("retry")}
              >
                从已完成步骤重试
              </button>
            )}
            {current.media?.candidates.map((c) => (
              <button
                className="btn btn--small btn--ghost"
                key={c.artifact_id}
                disabled={busy}
                onClick={() => void changeMedia(c.artifact_id)}
              >
                关联已有视频：{c.filename}
              </button>
            ))}
            {!current.video_available && current.source_url && (
              <button
                className="btn btn--small btn--ghost"
                onClick={() => onDownloadSource(current.source_url!)}
              >
                返回下载页获取视频
              </button>
            )}
            <details className="note-details">
              <summary>任务详情与资料管理</summary>
              <div>
                <p>
                  任务已用时 {formatDuration(current.elapsed_seconds) ?? "0:00"}
                  （含排队与重试等待） · {current.model}
                </p>
                <p>
                  文字与定位：{current.transcript_source?.label ?? "云端转写 · WhisperX 音频对齐"}
                  {current.transcript_source?.language ? ` · ${current.transcript_source.language}` : ""}
                </p>
                <p>
                  已请求 {current.usage.requests ?? 0} 次 · 费用预留 ¥
                  {(current.usage.reserved_yuan ?? 0).toFixed(3)}（非实际账单）
                  {current.usage.unknown_requests
                    ? ` · ${current.usage.unknown_requests} 次计费结果未知`
                    : ""}
                </p>
                <p>
                  {current.media?.retained !== false
                    ? "学习资料随笔记保留，移除关联后恢复下载区的过期清理规则。"
                    : "媒体关联已移除。"}
                </p>
                {!summaryActive(current.status) && (
                  <div className="note-toolbar">
                    {current.media?.retained !== false && (
                      <button
                        className="btn btn--small btn--quiet"
                        disabled={busy}
                        onClick={() =>
                          confirmUnlink
                            ? void changeMedia()
                            : setConfirmUnlink(true)
                        }
                      >
                        {confirmUnlink ? "确认移除媒体关联" : "移除媒体关联"}
                      </button>
                    )}
                    <button
                      className="btn btn--small btn--quiet"
                      disabled={busy}
                      onClick={() =>
                        confirmDelete
                          ? void act("delete")
                          : setConfirmDelete(true)
                      }
                    >
                      {confirmDelete ? "确认删除笔记与转录" : "删除笔记"}
                    </button>
                  </div>
                )}
              </div>
            </details>
          </aside>
          <article className="panel learning-content">
            <div className="note-tabs" role="tablist" aria-label="笔记内容">
              {[
                ["notes", "学习笔记"],
                ["mindmap", "思维导图"],
                ["transcript", "转录原文"],
              ].map(([id, label]) => (
                <button
                  key={id}
                  id={`note-tab-${id}`}
                  role="tab"
                  aria-controls="note-reading"
                  aria-selected={tab === id}
                  className={tab === id ? "is-active" : ""}
                  onClick={() => setTab(id)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div
              ref={reading}
              id="note-reading"
              className="note-body"
              role="tabpanel"
              aria-labelledby={`note-tab-${tab}`}
              onWheel={() => setManual(true)}
              onTouchMove={() => setManual(true)}
              onKeyDown={(e) => {
                if (
                  [
                    "PageDown",
                    "PageUp",
                    "ArrowDown",
                    "ArrowUp",
                    "Home",
                    "End",
                  ].includes(e.key)
                )
                  setManual(true);
              }}
              onScroll={(e) => {
                if (selection)
                  positions.current[`${selection}:${tab}`] =
                    e.currentTarget.scrollTop;
              }}
            >
              {tab === "notes" &&
                (result ? (
                  <>
                    <p className="note-overview">{result.overview}</p>
                    {result.limitations.length > 0 && (
                      <div className="note-limitations">
                        <h3>阅读提示</h3>
                        {result.limitations.map((s, i) => (
                          <p key={i}>{s}</p>
                        ))}
                      </div>
                    )}
                    {result.chapters.length > 0 && (
                      <>
                        <h3 className="note-section-title">章节大纲</h3>
                        {grouped.groups.map(({ chapter, points }, i) => (
                          <section className="knowledge-card" key={i}>
                            <h3 className="knowledge-card__title">
                              <span className="note-number">
                                {String(i + 1).padStart(2, "0")}
                              </span>
                              <span>{chapter.title}</span>
                            </h3>
                            <p className="knowledge-card__lead">
                              {chapter.summary}
                            </p>
                            {points.length > 0 && (
                              <ul className="note-points">
                                {points.map((p, k) => (
                                  <li key={k}>
                                    <span className="note-point__title">
                                      {p.title}
                                    </span>
                                    <span className="note-point__body">
                                      {p.explanation}
                                    </span>
                                  </li>
                                ))}
                              </ul>
                            )}
                            {sources(chapter)}
                          </section>
                        ))}
                      </>
                    )}
                    {grouped.loose.length > 0 && (
                      <>
                        <h3 className="note-section-title">延伸概念</h3>
                        {grouped.loose.map((p, i) => (
                          <section className="knowledge-card" key={i}>
                            <h3 className="knowledge-card__title">
                              <span className="knowledge-type">
                                {{
                                  concept: "核心概念",
                                  method: "方法步骤",
                                  conclusion: "关键结论",
                                }[p.type] ?? "知识点"}
                              </span>
                              <span>{p.title}</span>
                            </h3>
                            <p className="knowledge-card__lead">
                              {p.explanation}
                            </p>
                            {sources(p)}
                          </section>
                        ))}
                      </>
                    )}
                  </>
                ) : (
                  <p className="learning-empty">
                    学习笔记尚未生成。已完成的转录可在“转录原文”中查看。
                  </p>
                ))}
              {tab === "mindmap" && (
                <Suspense fallback={<p className="learning-empty">正在加载思维导图…</p>}>
                  <NoteMindmap notes={result ?? null} />
                </Suspense>
              )}
              {tab === "transcript" && (
                <>
                  <label className="sr-only" htmlFor="transcript-search">
                    搜索全部原文
                  </label>
                  <input
                    id="transcript-search"
                    className="transcript-search"
                    placeholder="搜索全部原文…"
                    value={query}
                    onChange={(e) => {
                      setSourceTarget(null);
                      setQuery(e.target.value);
                    }}
                  />
                  <div className="transcript-meta">
                    <span>
                      已加载 {segments.length} / {total} 条 · {current.transcript_source?.kind === "subtitle" ? "定位来自平台字幕" : "定位来自音频对齐"}
                    </span>
                    <a
                      href={`/api/summaries/${current.id}/export?kind=transcript&format=txt`}
                      title="导出全部原文，纯文字、不带时间戳，不受搜索和加载条数影响"
                    >
                      导出 TXT
                    </a>
                    {segments.length > 0 && (
                      <>
                        <a
                          href={`/api/summaries/${current.id}/export?kind=transcript&format=srt`}
                        >
                          导出 SRT
                        </a>
                        <a
                          href={`/api/summaries/${current.id}/export?kind=transcript&format=vtt`}
                        >
                          导出 VTT
                        </a>
                      </>
                    )}
                  </div>
                  {segments.some((s) => s.alignment !== "aligned") && (
                    <p className="field-note">
                      部分句子定位不可靠，字幕导出将跳过这些句子。
                    </p>
                  )}
                  <div className="transcript-follow">
                    <label>
                      <input
                        type="checkbox"
                        checked={follow}
                        onChange={(e) => {
                          setFollow(e.target.checked);
                          setManual(false);
                        }}
                      />{" "}
                      跟随播放
                    </label>
                    {manual && follow && (
                      <button
                        className="btn btn--small btn--ghost"
                        onClick={() => {
                          setManual(false);
                          if (playingId) setFocused(playingId);
                        }}
                      >
                        回到当前播放
                      </button>
                    )}
                  </div>
                  {segments.map((s) => (
                    <button
                      key={s.id}
                      id={`segment-${s.id}`}
                      className={`transcript-line ${focused === s.id ? "is-focused" : ""} ${playingId === s.id ? "is-playing" : ""}`}
                      onClick={() => seek(s.start_seconds, s.id)}
                    >
                      <time>
                        {s.start_seconds === null
                          ? "未对齐"
                          : (formatDuration(s.start_seconds) ?? "0:00")}
                      </time>
                      <span>{s.text}</span>
                    </button>
                  ))}
                  {!segments.length && (
                    <p className="learning-empty">
                      {query ? "未找到匹配原文。" : current.transcript_source?.kind === "subtitle" ? "等待读取平台字幕。" : "等待转写与对齐完成。"}
                    </p>
                  )}
                  {next !== null && (
                    <button
                      className="btn btn--ghost"
                      onClick={() => void more()}
                    >
                      加载更多原文
                    </button>
                  )}
                </>
              )}
            </div>
          </article>
        </div>
      )}
    </section>
  );
}

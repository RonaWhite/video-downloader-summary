import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { downloadMindmap } from "../mindmapExport";
import { Transformer } from "markmap-lib";
import { Markmap } from "markmap-view";
import { buildMindmapMarkdown } from "../notes";
import type { Notes } from "../summaryApi";

/** 节点正文超过这个像素宽度就换行，避免长句把整张图撑宽、自动缩放后看不清。 */
const NODE_MAX_WIDTH = 260;

export function NoteMindmap({ notes }: { notes: Notes | null }) {
  const host = useRef<HTMLDivElement>(null);
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  async function exportMap(format: "svg" | "png") {
    const svg = host.current?.querySelector("svg");
    if (!svg || exporting) return;
    setExporting(true); setExportError("");
    try { await downloadMindmap(svg, format); }
    catch (error) { setExportError(error instanceof Error ? error.message : "导出失败，请重试。"); }
    finally { setExporting(false); }
  }
  const markdown = useMemo(() => buildMindmapMarkdown(notes), [notes]);

  useLayoutEffect(() => {
    const container = host.current;
    const svg = container?.querySelector("svg");
    if (!markdown || !container || !svg) return;
    const transformer = new Transformer();
    const { root } = transformer.transform(markdown);
    const mindmap = Markmap.create(
      svg,
      {
        autoFit: true,
        // Avoid overlapping foreignObject text while Chromium repaints zoom/drag.
        duration: 0,
        paddingX: 16,
        spacingHorizontal: 90,
        spacingVertical: 10,
        nodeMinHeight: 18,
        maxWidth: NODE_MAX_WIDTH,
        // 默认只展开到章节一层，避免几十个要点一次铺满、自动缩放后字看不清。
        initialExpandLevel: 2,
        maxInitialScale: 1.2,
      },
      root,
    );
    let frame = 0;
    const observer = new ResizeObserver(() => {
      if (frame) window.cancelAnimationFrame(frame);
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        void mindmap.fit();
      });
    });
    observer.observe(container);
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      observer.disconnect();
      // markmap 自带的 ResizeObserver 带 100ms 节流，卸载后仍可能有一次排队中的
      // renderData → fit()；此时 svg 已脱离文档，d3-zoom 读 width.baseVal 会抛
      // "Could not resolve relative length"。先让 fit 变空操作，再打断过渡并销毁。
      mindmap.fit = () => Promise.resolve();
      mindmap.svg.interrupt();
      mindmap.destroy();
      // markmap 会给 svg 追加 "markmap <id>" 类名，卸载时还原，避免重复挂载后越积越多。
      svg.setAttribute("class", "note-mindmap__svg");
    };
  }, [markdown]);

  if (!markdown) {
    return (
      <p className="learning-empty">
        生成学习笔记后，这里会出现可交互的思维导图。
      </p>
    );
  }
  return (
    <div className="note-mindmap" ref={host} onDragStart={event => event.preventDefault()}>
      <div className="note-mindmap__toolbar" aria-label="导图导出">
        <span>导出当前展开内容</span>
        <button type="button" disabled={exporting} onClick={() => void exportMap("png")}>下载 PNG</button>
        <button type="button" disabled={exporting} onClick={() => void exportMap("svg")}>下载 SVG</button>
      </div>
      {exportError ? <p role="alert">{exportError}</p> : null}
      <svg className="note-mindmap__svg" role="img" aria-label="学习内容思维导图" />
      <p className="note-mindmap__hint">点章节右侧的圆点可以展开该章的要点</p>
    </div>
  );
}

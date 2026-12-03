import { useLayoutEffect, useMemo, useRef } from "react";
import { Transformer } from "markmap-lib";
import { Markmap } from "markmap-view";

const TYPE_LABELS: Record<string, string> = {
  concept: "核心概念",
  method: "方法步骤",
  conclusion: "关键结论",
};

const MAX_POINT_CHARS = 56;
/** 节点正文超过这个像素宽度就换行，避免长句把整张图撑宽、自动缩放后看不清。 */
const NODE_MAX_WIDTH = 260;

/** 把一段文字压成单行，过长时截断到 120 字以内。 */
function clip(text: string, max = MAX_POINT_CHARS) {
  const value = text.replace(/\s+/g, " ").trim();
  if (value.length <= max) return value;
  return `${value.slice(0, max).trimEnd()}…`;
}

/** 标题同样要压成单行，避免 markdown 标题语法被换行打断。 */
function heading(text: string) {
  return clip(text.replace(/\s+/g, " ").trim() || "未命名", 200);
}

/**
 * 由已有的章节与知识点拼出 markmap 的 Markdown。
 * 空的分组不生成标题，避免出现空节点。
 */
function buildMindmapMarkdown(
  chapters: MindmapChapter[],
  knowledgePoints: MindmapKnowledgePoint[],
) {
  const chapterNodes = chapters
    .map((chapter) => {
      const body = chapter.summary?.trim();
      return [`### ${heading(chapter.title)}`, body ? `- ${clip(body)}` : ""]
        .filter(Boolean)
        .join("\n");
    })
    .filter(Boolean);
  const knowledgeNodes = knowledgePoints
    .map((point) => {
      const body = point.explanation?.trim();
      const label = TYPE_LABELS[point.type] ?? "";
      const value = body ? (label ? `[${label}] ${clip(body)}` : clip(body)) : label ? `[${label}]` : "";
      return [`### ${heading(point.title)}`, value ? `- ${value}` : ""]
        .filter(Boolean)
        .join("\n");
    })
    .filter(Boolean);
  if (!chapterNodes.length && !knowledgeNodes.length) return "";
  const sections = ["# 学习导图"];
  if (chapterNodes.length) sections.push("## 章节大纲", chapterNodes.join("\n\n"));
  if (knowledgeNodes.length) sections.push("## 核心知识", knowledgeNodes.join("\n\n"));
  return sections.join("\n\n");
}

interface MindmapChapter {
  title: string;
  summary: string;
}

interface MindmapKnowledgePoint {
  title: string;
  explanation: string;
  type: string;
}

export function NoteMindmap({
  chapters,
  knowledgePoints,
}: {
  chapters: MindmapChapter[];
  knowledgePoints: MindmapKnowledgePoint[];
}) {
  const host = useRef<HTMLDivElement>(null);
  const markdown = useMemo(
    () => buildMindmapMarkdown(chapters, knowledgePoints),
    [chapters, knowledgePoints],
  );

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
        duration: 300,
        paddingX: 16,
        spacingHorizontal: 90,
        spacingVertical: 10,
        nodeMinHeight: 18,
        maxWidth: NODE_MAX_WIDTH,
        initialExpandLevel: 3,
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
    <div className="note-mindmap" ref={host}>
      <svg className="note-mindmap__svg" role="img" aria-label="学习内容思维导图" />
    </div>
  );
}

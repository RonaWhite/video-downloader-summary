import { useLayoutEffect, useMemo, useRef } from "react";
import { Transformer } from "markmap-lib";
import { Markmap } from "markmap-view";
import { groupKnowledge } from "../notes";
import type { Notes } from "../summaryApi";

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
 * 由学习笔记拼出 markmap 的 Markdown。
 *
 * 知识点按原文依据归到对应章节下面，和「学习笔记」面板保持同一棵树；
 * 归不进任何章节的通用概念放在「延伸概念」里，不再单独列一份「核心知识」。
 */
function buildMindmapMarkdown(notes: Notes | null) {
  const { groups, loose } = groupKnowledge(notes);
  const nodes: string[] = [];
  for (const { chapter, points } of groups) {
    const body = chapter.summary?.trim();
    const children = [`- ${clip(body)}`];
    for (const point of points) {
      const label = TYPE_LABELS[point.type] ?? "";
      const text = point.explanation?.trim();
      const value = text ? (label ? `[${label}] ${clip(text)}` : clip(text)) : label;
      children.push(`- ${point.title ? `**${heading(point.title)}**：` : ""}${value}`);
    }
    nodes.push(`### ${heading(chapter.title)}\n${children.filter(Boolean).join("\n")}`);
  }
  if (loose.length) {
    const children = loose.map((point) => {
      const label = TYPE_LABELS[point.type] ?? "";
      const text = point.explanation?.trim();
      const value = text ? (label ? `[${label}] ${clip(text)}` : clip(text)) : label;
      return `- ${point.title ? `**${heading(point.title)}**：` : ""}${value}`;
    });
    nodes.push(`## 延伸概念\n${children.join("\n")}`);
  }
  if (!nodes.length) return "";
  return ["# 学习导图", ...nodes].join("\n\n");
}

export function NoteMindmap({ notes }: { notes: Notes | null }) {
  const host = useRef<HTMLDivElement>(null);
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
        duration: 300,
        paddingX: 16,
        spacingHorizontal: 90,
        spacingVertical: 10,
        nodeMinHeight: 18,
        maxWidth: NODE_MAX_WIDTH,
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
    <div className="note-mindmap" ref={host}>
      <svg className="note-mindmap__svg" role="img" aria-label="学习内容思维导图" />
      <p className="note-mindmap__hint">点章节右侧的圆点可以展开该章的要点</p>
    </div>
  );
}

import type { Notes, SourceItem } from "./summaryApi";

type Chapter = Notes["chapters"][number];
type Point = Notes["knowledge_points"][number];

export interface ChapterGroup {
  chapter: Chapter;
  points: Point[];
}

export interface GroupedNotes {
  groups: ChapterGroup[];
  /** 跨章节、不属于任何一章的通用概念（术语表性质），单独放在文末。 */
  loose: Point[];
}

/**
 * 把知识点归到它最贴近的章节里。
 *
 * 模型生成的知识点几乎都是「某一章内容的细化」，和章节大纲讲的是同一件事。
 * 用原文依据句子的交集判断归属，不需要再次调用模型，已有笔记也能直接生效：
 * 正文与导图共用同一棵树，界面上不再单独列一份「核心知识」。
 * 交集为 0 的知识点保留为「延伸概念」，避免丢掉跨章节的通用概念。
 */
export function groupKnowledge(notes: Notes | null): GroupedNotes {
  const chapters = notes?.chapters ?? [];
  const points = notes?.knowledge_points ?? [];
  const groups: ChapterGroup[] = chapters.map((chapter) => ({
    chapter,
    points: [],
  }));
  const owners = chapters.map((chapter) => new Set(chapter.source_segment_ids));
  const loose: Point[] = [];
  for (const point of points) {
    const ids = point.source_segment_ids ?? [];
    let best = -1;
    let bestHits = 0;
    owners.forEach((owned, index) => {
      const hits = ids.filter((id) => owned.has(id)).length;
      if (hits > bestHits) {
        bestHits = hits;
        best = index;
      }
    });
    if (best >= 0) groups[best].points.push(point);
    else loose.push(point);
  }
  return { groups, loose };
}

/** 章节或知识点能点回原文的句子数量。 */
export function sourceCount(item: SourceItem): number {
  return item.source_segment_ids?.length ?? 0;
}

const TYPE_LABELS: Record<string, string> = {
  concept: "核心概念",
  method: "方法步骤",
  conclusion: "关键结论",
};

const MAX_POINT_CHARS = 56;

/** 把一段文字压成单行，过长时截断。 */
function clip(text: string, max = MAX_POINT_CHARS) {
  const value = text.replace(/\s+/g, " ").trim();
  if (value.length <= max) return value;
  return `${value.slice(0, max).trimEnd()}…`;
}

/** 标题同样压成单行，避免 markdown 标题语法被换行打断。 */
function heading(text: string) {
  return clip(text.replace(/\s+/g, " ").trim() || "未命名", 200);
}

function pointLine(point: Point) {
  const label = TYPE_LABELS[point.type] ?? "";
  const text = point.explanation?.trim();
  const value = text ? (label ? `[${label}] ${clip(text)}` : clip(text)) : label;
  return `- ${point.title ? `**${heading(point.title)}**：` : ""}${value}`;
}

/**
 * 由学习笔记拼出 markmap 的 Markdown。
 *
 * 章节与「延伸概念」都用二级标题：markmap 按标题层级建树，如果章节用三级、
 * 而延伸概念用二级，浅层级标题会把前面的深层级章节吞掉，整棵章节树消失。
 */
export function buildMindmapMarkdown(notes: Notes | null) {
  const { groups, loose } = groupKnowledge(notes);
  const nodes: string[] = [];
  for (const { chapter, points } of groups) {
    const lead = clip(chapter.summary ?? "");
    const children = [...(lead ? [`- ${lead}`] : []), ...points.map(pointLine)];
    nodes.push(`## ${heading(chapter.title)}\n${children.join("\n")}`);
  }
  if (loose.length) {
    nodes.push(`## 延伸概念\n${loose.map(pointLine).join("\n")}`);
  }
  if (!nodes.length) return "";
  return ["# 学习导图", ...nodes].join("\n\n");
}

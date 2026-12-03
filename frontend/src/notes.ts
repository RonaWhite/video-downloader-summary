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

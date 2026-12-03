import { describe, expect, it } from "vitest";

import { buildMindmapMarkdown, groupKnowledge, sourceCount } from "./notes";
import type { Notes } from "./summaryApi";

function point(title: string, ids: string[], type = "concept") {
  return {
    title,
    explanation: `${title}的解释`,
    type,
    source_segment_ids: ids,
    start_seconds: null,
    end_seconds: null,
  };
}

function chapter(title: string, ids: string[]) {
  return {
    title,
    summary: `${title}的概要`,
    source_segment_ids: ids,
    start_seconds: null,
    end_seconds: null,
  };
}

describe("groupKnowledge", () => {
  it("把知识点按原文依据归到最贴近的章节", () => {
    const notes: Notes = {
      overview: "总览",
      limitations: [],
      chapters: [
        chapter("第一章", ["s1", "s2", "s3"]),
        chapter("第二章", ["s10", "s11"]),
      ],
      knowledge_points: [
        point("一的知识", ["s1", "s2"]),
        point("二的知识", ["s11"]),
        point("一的知识二", ["s3"]),
      ],
    };
    const { groups, loose } = groupKnowledge(notes);
    expect(groups.map((g) => g.points.map((p) => p.title))).toEqual([
      ["一的知识", "一的知识二"],
      ["二的知识"],
    ]);
    expect(loose).toEqual([]);
  });

  it("交集为零的知识点单独留在延伸概念里", () => {
    const notes: Notes = {
      overview: "总览",
      limitations: [],
      chapters: [chapter("第一章", ["s1"])],
      knowledge_points: [point("跨章概念", ["s9"]), point("章内概念", ["s1"])],
    };
    const { groups, loose } = groupKnowledge(notes);
    expect(groups[0].points.map((p) => p.title)).toEqual(["章内概念"]);
    expect(loose.map((p) => p.title)).toEqual(["跨章概念"]);
  });

  it("多个章节都有交集时归给交集最多的那章", () => {
    const notes: Notes = {
      overview: "总览",
      limitations: [],
      chapters: [chapter("A", ["s1"]), chapter("B", ["s2", "s3", "s4"])],
      knowledge_points: [point("偏B", ["s2", "s3"])],
    };
    const { groups } = groupKnowledge(notes);
    expect(groups[0].points).toEqual([]);
    expect(groups[1].points.map((p) => p.title)).toEqual(["偏B"]);
  });

  it("没有笔记时不抛错", () => {
    expect(groupKnowledge(null)).toEqual({ groups: [], loose: [] });
  });

  it("章节没有知识点时保留空组，正文仍显示章节", () => {
    const notes: Notes = {
      overview: "总览",
      limitations: [],
      chapters: [chapter("只有一个章节", ["s1"])],
      knowledge_points: [],
    };
    const { groups } = groupKnowledge(notes);
    expect(groups).toHaveLength(1);
    expect(groups[0].points).toEqual([]);
  });
});

describe("sourceCount", () => {
  it("统计原文依据条数", () => {
    expect(sourceCount(chapter("x", ["a", "b", "c"]))).toBe(3);
  });
});

describe("buildMindmapMarkdown", () => {
  it("章节与延伸概念使用同一级标题，避免浅层标题吞掉章节树", () => {
    const notes: Notes = {
      overview: "总览",
      limitations: [],
      chapters: [chapter("第一章", ["s1"]), chapter("第二章", ["s2"])],
      knowledge_points: [point("章内概念", ["s1"]), point("跨章概念", ["s9"])],
    };
    const md = buildMindmapMarkdown(notes);
    expect(md.startsWith("# 学习导图")).toBe(true);
    expect(md).toContain("## 第一章");
    expect(md).toContain("## 第二章");
    expect(md).toContain("## 延伸概念");
    expect(md).not.toContain("### ");
  });

  it("没有笔记时返回空字符串", () => {
    expect(buildMindmapMarkdown(null)).toBe("");
  });
});

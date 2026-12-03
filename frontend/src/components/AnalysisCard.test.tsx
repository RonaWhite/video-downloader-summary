import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import type { Analysis } from "../api";
import { AnalysisCard } from "./AnalysisCard";

const analysis: Analysis = {
  id: "an_cover", url: "https://www.bilibili.com/video/BV1", platform: "bilibili",
  status: "succeeded", title: "测试视频", uploader: "作者", duration_seconds: 30,
  extractor: "BiliBili", options: [], error: null, created_at: null, updated_at: null,
  meta: {
    thumbnail_url: "/api/analyses/an_cover/thumbnail", description: "第一行简介\n第二行简介",
    view_count: 100, like_count: null, comment_count: null, upload_date: null,
    tags: [], channel: null, webpage_url: null,
  },
};

function render(value: Analysis) {
  return renderToStaticMarkup(<AnalysisCard analysis={value} platforms={[]}
    selectedOptionId={null} starting={false} queued={false} startError={null}
    onSelect={() => {}} onStart={() => {}} onRetry={() => {}} />);
}

describe("analysis display essentials", () => {
  it("eagerly loads same-origin cover and preserves description line breaks", () => {
    const html = render(analysis);
    expect(html).toContain('src="/api/analyses/an_cover/thumbnail"');
    expect(html).toContain('loading="eager"');
    expect(html).toContain('fetchPriority="high"');
    expect(html).not.toContain('loading="lazy"');
    expect(html).toContain("第一行简介\n第二行简介");
    expect(html).toContain("white-space:pre-wrap");
  });

  it("explains unavailable source metadata instead of silently omitting it", () => {
    const html = render({ ...analysis, meta: { ...analysis.meta, thumbnail_url: null, description: "-" } });
    expect(html).toContain("源站未提供封面");
    expect(html).toContain("源站未提供简介");
  });
});

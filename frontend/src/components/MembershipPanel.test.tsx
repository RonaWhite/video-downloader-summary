import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MembershipPanel } from "./MembershipPanel";
import { newIdempotencyKey } from "../billingApi";

describe("membership purchase entry", () => {
  it("opens a named native dialog and states what is free and what is paid", () => {
    const html = renderToStaticMarkup(<MembershipPanel />);
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain("<dialog");
    expect(html).toContain('aria-labelledby="membership-title"');
    expect(html).toContain('aria-label="关闭会员窗口"');
    // The free promise for downloads must stay visible next to the paid plan.
    expect(html).toContain("视频下载一直免费、不限次数");
    expect(html).toContain("30 天内不限次数");
  });

  it("sends a fresh idempotency key per purchase attempt", () => {
    const first = newIdempotencyKey();
    const second = newIdempotencyKey();
    expect(first).toMatch(/^[0-9a-f]{32}$/);
    expect(second).not.toBe(first);
  });
});

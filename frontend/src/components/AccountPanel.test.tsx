import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { AccountPanel } from "./AccountPanel";

describe("account presentation safeguards", () => {
  it("provides a named native dialog and accurate account messaging", () => {
    const html = renderToStaticMarkup(<AccountPanel />);
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain('<dialog');
    expect(html).toContain('aria-labelledby="account-title"');
    expect(html).toContain('aria-label="关闭账号窗口"');
    expect(html).toContain("每日免费额度与会员购买已生效");
    expect(html).not.toContain("已发送邮件");
  });
});

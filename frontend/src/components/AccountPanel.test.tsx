import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { AccountPanel } from "./AccountPanel";

describe("account presentation safeguards", () => {
  it("provides a named native dialog and unambiguous development-only messaging", () => {
    const html = renderToStaticMarkup(<AccountPanel />);
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain('<dialog');
    expect(html).toContain('aria-labelledby="account-title"');
    expect(html).toContain('aria-label="关闭账号窗口"');
    expect(html).toContain("本地开发测试");
    expect(html).toContain("每日免费额度与会员购买已生效");
    expect(html).toContain("不发送真实邮件");
    expect(html).not.toContain("已发送邮件");
  });
});

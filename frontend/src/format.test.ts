import { afterEach, describe, expect, it, vi } from "vitest";

import {
  analysisStatusLabel,
  detectPlatform,
  extractShareUrl,
  formatBytes,
  formatCount,
  formatDate,
  formatDuration,
  formatEta,
  formatExpiry,
  formatSpeed,
  isJobActive,
  jobProgressPercent,
  jobStatusLabel,
  jobStatusTone,
  platformLabel,
} from "./format";

afterEach(() => {
  vi.useRealTimers();
});

describe("formatBytes", () => {
  it("空值与非法值返回 null", () => {
    expect(formatBytes(null)).toBeNull();
    expect(formatBytes(undefined)).toBeNull();
    expect(formatBytes(0)).toBeNull();
    expect(formatBytes(-1)).toBeNull();
    expect(formatBytes(Number.NaN)).toBeNull();
  });

  it("按 1024 进制换算并保留一位小数", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1024)).toBe("1.0 KB");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(1024 * 1024)).toBe("1.0 MB");
    expect(formatBytes(1024 ** 3)).toBe("1.0 GB");
  });

  it("达到 100 及以上时取整", () => {
    expect(formatBytes(100 * 1024)).toBe("100 KB");
  });
});

describe("formatSpeed", () => {
  it("复用字节格式化并追加每秒", () => {
    expect(formatSpeed(2048)).toBe("2.0 KB/s");
    expect(formatSpeed(null)).toBeNull();
  });
});

describe("formatDuration", () => {
  it("小于一小时输出 分:秒", () => {
    expect(formatDuration(0)).toBe("00:00");
    expect(formatDuration(65)).toBe("01:05");
    expect(formatDuration(3599)).toBe("59:59");
  });

  it("超过一小时输出 时:分:秒", () => {
    expect(formatDuration(3725)).toBe("1:02:05");
  });

  it("非法值返回 null", () => {
    expect(formatDuration(-3)).toBeNull();
    expect(formatDuration(null)).toBeNull();
  });
});

describe("formatEta", () => {
  it("按秒 / 分钟 / 小时分段", () => {
    expect(formatEta(30.2)).toBe("约 31 秒");
    expect(formatEta(90)).toBe("约 2 分钟");
    expect(formatEta(7200)).toBe("约 2.0 小时");
  });

  it("非正数与非法值返回 null", () => {
    expect(formatEta(0)).toBeNull();
    expect(formatEta(null)).toBeNull();
  });
});

describe("formatExpiry", () => {
  it("按剩余小时数输出有效期", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-01T00:00:00Z"));
    expect(formatExpiry("2026-12-01T05:00:00Z")).toBe("5 小时内有效");
  });

  it("已过期提示即将清理", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-01T00:00:00Z"));
    expect(formatExpiry("2026-11-30T00:00:00Z")).toBe("即将清理");
  });

  it("空值与非法时间返回 null", () => {
    expect(formatExpiry(null)).toBeNull();
    expect(formatExpiry("not-a-date")).toBeNull();
  });
});

describe("状态文案与色调", () => {
  it("任务状态翻译并回退原值", () => {
    expect(jobStatusLabel("postprocessing")).toBe("合并 / 转码中");
    expect(jobStatusLabel("unknown")).toBe("unknown");
  });

  it("解析状态翻译", () => {
    expect(analysisStatusLabel("extracting")).toBe("解析中");
  });

  it("isJobActive 仅在活跃态返回 true", () => {
    expect(isJobActive("queued")).toBe(true);
    expect(isJobActive("cancelling")).toBe(true);
    expect(isJobActive("succeeded")).toBe(false);
    expect(isJobActive("failed")).toBe(false);
  });

  it("jobStatusTone 映射到五种色调", () => {
    expect(jobStatusTone("downloading")).toBe("active");
    expect(jobStatusTone("succeeded")).toBe("success");
    expect(jobStatusTone("failed")).toBe("danger");
    expect(jobStatusTone("cancelled")).toBe("muted");
    expect(jobStatusTone("queued")).toBe("queued");
  });
});

describe("detectPlatform", () => {
  const platforms = [
    { id: "bilibili", hosts: ["bilibili.com", "b23.tv"] },
    { id: "douyin", hosts: ["douyin.com"] },
  ];

  it("识别主域名与短链", () => {
    expect(detectPlatform("https://www.bilibili.com/video/BV1xx411c7mD", platforms)).toBe("bilibili");
    expect(detectPlatform("https://b23.tv/abc123", platforms)).toBe("bilibili");
  });

  it("大小写与子域名不敏感", () => {
    expect(detectPlatform("HTTPS://WWW.BILIBILI.COM/video/BV1", platforms)).toBe("bilibili");
  });

  it("非白名单域名与非法输入返回 null", () => {
    expect(detectPlatform("https://example.com/watch?v=1", platforms)).toBeNull();
    expect(detectPlatform("not a url", platforms)).toBeNull();
    expect(detectPlatform("   ", platforms)).toBeNull();
  });
});

describe("extractShareUrl", () => {
  it("从分享文案里取出链接并去掉中文", () => {
    expect(
      extractShareUrl(
        "7.43 复制打开抖音，看看【某某的作品】 https://v.douyin.com/iAbCdEf/ 复制此链接，打开Dou音搜索",
      ),
    ).toBe("https://v.douyin.com/iAbCdEf/");
    expect(extractShareUrl("【标题】看看这个 http://xhslink.com/o/8EdAsqD7SKT，快来看")).toBe(
      "http://xhslink.com/o/8EdAsqD7SKT",
    );
    expect(extractShareUrl("看这个 https://b23.tv/abc123 。")).toBe("https://b23.tv/abc123");
    expect(extractShareUrl("视频 https://b23.tv/abc123👍")).toBe("https://b23.tv/abc123");
  });

  it("纯链接与没有链接的文案都返回 null，交给原有校验", () => {
    expect(extractShareUrl("https://b23.tv/abc123")).toBeNull();
    expect(extractShareUrl("这段文字里没有链接")).toBeNull();
    expect(extractShareUrl("   ")).toBeNull();
    expect(extractShareUrl("https://")).toBeNull();
  });

  it("detectPlatform 能直接从分享文案识别平台", () => {
    const platforms = [{ id: "bilibili", hosts: ["bilibili.com", "b23.tv"] }];
    expect(detectPlatform("看这个 https://b23.tv/abc123 ，不错", platforms)).toBe("bilibili");
  });
});

describe("jobProgressPercent", () => {
  it("按已下载与总量计算并夹在 0-100", () => {
    expect(jobProgressPercent({ downloaded_bytes: 50, total_bytes: 200 })).toBe(25);
    expect(jobProgressPercent({ downloaded_bytes: 300, total_bytes: 200 })).toBe(100);
    expect(jobProgressPercent({ downloaded_bytes: -5, total_bytes: 200 })).toBe(0);
  });

  it("数据不足返回 null", () => {
    expect(jobProgressPercent(null)).toBeNull();
    expect(jobProgressPercent({})).toBeNull();
    expect(jobProgressPercent({ downloaded_bytes: 10, total_bytes: 0 })).toBeNull();
  });
});

describe("platformLabel", () => {
  it("按 id 查中文名，未知 id 回退自身", () => {
    const platforms = [{ id: "bilibili", label: "哔哩哔哩" }];
    expect(platformLabel("bilibili", platforms)).toBe("哔哩哔哩");
    expect(platformLabel("douyin", platforms)).toBe("douyin");
  });
});

describe("formatCount", () => {
  it("万 / 亿 分档", () => {
    expect(formatCount(999)).toBe("999");
    expect(formatCount(12_345)).toBe("1.2 万");
    expect(formatCount(1_234_567)).toBe("123 万");
    expect(formatCount(250_000_000)).toBe("2.5 亿");
  });

  it("空值与负数返回 null", () => {
    expect(formatCount(null)).toBeNull();
    expect(formatCount(undefined)).toBeNull();
    expect(formatCount(-1)).toBeNull();
  });
});

describe("formatDate", () => {
  it("ISO 日期转本地短写法", () => {
    expect(formatDate("2026-12-03")).toBe("2026-12-03");
    expect(formatDate(null)).toBeNull();
  });
});

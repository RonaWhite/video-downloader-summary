# 视频坞 ClipSave · GitHub 推广清单

> 版本：2026-12-03  
> 目标：让「视频下载器 / B站下载 / 抖音下载 / 小红书下载 / 快手下载 / 视频转 MP3 / AI 视频总结」这些词，在 GitHub 搜索、中文技术社区和社交平台上有稳定入口。  
> 原则：先有一个能打的主打项目，再把仓库门面、内容、分发做扎实；不刷星、不群发、不冒充用户。

## 1. 定位一句话

**视频坞 ClipSave：自托管的四平台视频下载器 + AI 学习总结。**  
粘贴 B站 / 抖音 / 小红书 / 快手链接，保存 MP4 或 MP3；下载后生成章节大纲、思维导图和可检索的原文笔记。视频下载永久免费，AI 总结每日 3 次免费。

对外不要写成「万能下载器」「支持所有平台」「无水印」；这三类说法既不准确，也容易招来平台投诉。

## 2. 仓库门面（P0）

### 2.1 Description

GitHub 仓库右上角 Description 建议 120 字符以内，核心词前置：

> 免费视频下载器 + AI 学习总结：B站/抖音/小红书/快手视频下载，MP4/MP3，字幕优先生成笔记与思维导图。自托管，yt-dlp + FastAPI + React。

如果嫌长，用：

> 免费视频下载器与 AI 总结：B站/抖音/小红书/快手，MP4/MP3，生成学习笔记与思维导图。

### 2.2 Topics

在仓库首页「About」→ 齿轮 → Topics 填（最多 20 个，按优先级）：

`video-downloader`、`bilibili`、`douyin`、`xiaohongshu`、`kuaishou`、`yt-dlp`、`fastapi`、`react`、`typescript`、`ai-summary`、`video-summary`、`whisperx`、`deepseek`、`self-hosted`、`ffmpeg`、`markmap`、`srt`、`video-to-mp3`、`chinese`

不要填与项目无关的热门 topic；GitHub 搜索会看 topic 匹配。

### 2.3 社交预览图

- 上传 `docs/assets/github-social.png`（1280×640）到 Settings → Social preview。
- 图里已经包含品牌、核心卖点、GitHub 地址；不要在图上放会过期的「即将上线」。
- 如果后续换品牌色/域名，同步重做，不要用旧图。

### 2.4 README 首屏

当前 `README.md` 首屏是纯文字，建议改成：

```markdown
# 视频坞 ClipSave

> 喜欢的视频，一键存到本地。

免费视频下载器 + AI 学习总结：粘贴 B站 / 抖音 / 小红书 / 快手链接，保存 MP4 或 MP3；
下载后生成章节大纲、思维导图与可检索原文。自托管，数据留在自己的机器。

[快速开始](#快速开始) · [功能](#特性) · [AI 总结](#学习总结) · [部署边界](#免责声明) · [文档](#文档)

![视频坞 ClipSave](docs/assets/github-social.png)
```

首屏 1–2 段要自然出现「视频下载器」「B站」「抖音」「小红书」「快手」「MP3」「AI 总结」，不要堆砌。

### 2.5 README 准确性（已处理）

- [x] 会员状态统一：开头已改为「Stripe 一次性开通 30 天，不自动续费；未配置密钥时使用本地模拟收银台」，不再写「会员与支付尚未接入」。
- [x] 账号说明保留「真实邮件尚未接入」，去掉「卡密会员」这个容易与 Stripe 混淆的旧说法。
- [x] 保留「本机单实例，请勿直接暴露到公网」的安全声明；不要为了推广删掉。
- [x] AI 总结只写已实现能力：字幕优先、音频转录回退、章节大纲、知识点、思维导图、原文、Markdown / TXT / SRT / VTT 导出；不写「问答」「视频画面理解」。

README 是脸面，但准确比华丽重要。把「本机工具」和「未来公网服务」的边界写清楚，反而更容易获得技术用户信任。

## 3. 仓库结构（让访客 30 秒看懂）

建议 README 的章节顺序：

1. 一句话 + 封面图 + 徽章（License、Python、Node、React）。
2. 特性表：四平台、MP4/MP3、任务中心、AI 总结、字幕优先、导出格式。
3. 截图 / GIF：下载工作台、学习页、思维导图；用当前品牌截图，不要用旧「拾流」或「即将上线」。
4. 快速开始：Windows 一键脚本 + 手动步骤；注明只支持本机、默认 127.0.0.1。
5. 平台支持表：域名、实测状态、Cookie 策略。
6. AI 总结：字幕优先、无字幕回退、费用、每日额度。
7. 架构图：React → FastAPI → Worker → yt-dlp / FFmpeg / SQLite。
8. 配置表：只列常用变量，密钥不示例。
9. 测试与验收：命令、最近结果。
10. 已知限制 / 免责声明：公网未硬化、平台风控、版权。
11. 文档索引、License、第三方许可。

## 4. GitHub 站内 SEO

- **仓库名**：`video-downloader-summary` 已包含核心词，暂不改名；改名会破坏外链，GitHub 重定向也不保证永久。
- **About**：Description + Topics + Website（域名上线后再填 `https://shipinwu.top`）。
- **README 标题层级**：H1 只一个；H2 用「视频下载」「AI 学习总结」「平台支持」「快速开始」等含关键词的短语。
- **图片 alt**：`![视频坞下载工作台](...)`，不要写 `![screenshot](...)`。
- **内链**：README 链接到 `docs/SEO优化方案.md`、`docs/部署与域名方案.md`、`docs/验收报告.md`；文档之间互链。
- **Release**：打 `v0.1.0` 标签，写清功能与限制；Release 页面也会被搜索。
- **Issues / Discussions**：开「功能建议」「Bug 反馈」模板；真实用户提问会带来长尾词。
- **License**：MIT，README 底部放徽章；第三方许可保留。

## 5. 内容分发（按优先级）

### 5.1 编程导航（codefather.cn）

- 在「项目」/「开源」板块发一篇：项目背景、解决什么问题、技术栈、截图、本地运行步骤、已知限制。
- 标题用「我做了一个四平台视频下载 + AI 总结工具」这类第一人称，不要纯关键词堆砌。
- 文末放 GitHub 与站点链接；按社区规则，先参与互动再发广告。

### 5.2 掘金

- 写技术向：`yt-dlp` 多平台解析、FastAPI SSE 任务进度、字幕优先与 WhisperX 对齐、React 学习页布局。
- 一篇只讲一个点，标题具体；不要「全网最强」。
- 文末自然带仓库链接；避免纯导流。

### 5.3 V2EX

- 发在「分享创造」节点，标题朴素：`分享一个自托管的视频下载 + AI 总结工具`。
- 正文写清：本机运行、需自己配 API Key、不提供去水印、公网未硬化。
- 及时回复；V2EX 对广告很敏感，真诚比文案重要。

### 5.4 Reddit

- 适合 `r/selfhosted`、`r/DataHoarder`、`r/opensource`；先读版规，很多版要求账号有历史、禁止纯自推。
- 英文标题：`I built a self-hosted video downloader + AI summarizer for Bilibili/Douyin/Xiaohongshu/Kuaishou`。
- 强调 self-hosted、no cloud upload、no account cookies；不要承诺去水印。
- 一次只发一个版，按反馈迭代，不要跨版刷屏。

### 5.5 X / Twitter、Mastodon、Bluesky

- 一条短推：一句话 + GIF + GitHub 链接；GIF 展示「粘贴链接 → 下载 → 生成导图」。
- 标签少量：`#opensource #selfhosted #videodownloader`；不要堆中文关键词。

### 5.6 B站 / 小红书 / 抖音

- 用产品本身做一条「我怎么把 2 小时课程变成一页笔记」的演示；这是最自然的 dogfooding。
- 视频简介放 GitHub 与站点；不要引导去水印。
- 评论区置顶常见问题：免费额度、是否需要登录、是否上传云端。

### 5.7 少数派 / 阮一峰周刊 / HelloGitHub

- 少数派偏体验文：`我把视频下载、转 MP3 和 AI 笔记放进了同一个本机工具`。
- HelloGitHub、阮一峰周刊有投稿入口；按当期主题投，不要一次投多个。
- 被收录后回头看引荐流量与 issue 质量。

## 6. 发布节奏（30 天）

| 时间 | 动作 | 目标 |
|---|---|---|
| D1–D3 | 修 README 矛盾、上传社交预览、补 Topics、打 v0.1.0 Release | 门面完整 |
| D4–D7 | 编程导航 + 掘金各 1 篇 | 中文技术圈首波 |
| D8–D14 | V2EX 分享创造 + X 短推 + 1 条演示 GIF | 真实反馈 |
| D15–D21 | 根据 issue 修 1–2 个高频问题，发 Release notes | 可信度 |
| D22–D30 | 少数派/HelloGitHub 投稿；Reddit 选 1 个版 | 长尾与外链 |

不要一天发 10 个平台；社区会判定为 spam，且你来不及回复。

## 7. 转化路径

- GitHub README → 站点首页 → `/#workbench` 开始下载。
- 站点静态页 → 对应教程 → 回首页工作台。
- 技术文章 → GitHub → Release → 文档。
- 用 UTM 区分来源：`https://shipinwu.top/?utm_source=github&utm_medium=readme`；静态页同理。
- 观察：GitHub Traffic（views/clones/referrers）、站点来源、issue 关键词、Star 转化率。不要只看 Star。

## 8. 不要做

- 不买星、不刷 fork、不互星群。
- 不在无关 issue / PR 里贴链接。
- 不冒充用户写「太好用了」。
- 不写「全网最强」「永久免费无限制」这类绝对化文案。
- 不删掉 README 的公网未硬化警告来显得「更产品化」。
- 不承诺去水印、破解、付费内容免费下。

## 9. 验收清单

- [ ] Description 含核心词，120 字符内。
- [ ] Topics 15–20 个，全部相关。
- [ ] Social preview 已上传，1280×640，无过期文案。
- [ ] README 首屏有封面、一句话、导航、关键词自然出现。
- [ ] README 的会员状态与代码一致，公网警告保留。
- [ ] 有 v0.1.0 Release。
- [ ] 有 Bug / 功能建议 issue 模板。
- [ ] 至少 2 篇技术文章、1 次社区分享、1 条演示 GIF。
- [ ] 所有外链可点，GitHub → 站点 → 工作台路径通。
- [ ] 记录首月 Traffic 与来源，下一轮按数据调整。

---

## 附：相关文档

- [SEO 优化方案](SEO优化方案.md)
- [部署与域名方案](部署与域名方案.md)
- [项目阶段总结](项目阶段总结.md)

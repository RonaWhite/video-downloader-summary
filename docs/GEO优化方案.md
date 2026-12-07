# 视频坞 ClipSave — GEO 优化方案

> 版本：2026-12-03  
> 范围：**站内 GEO（Generative Engine Optimization）**，让 AI 搜索/对话引擎更容易抓取、理解、引用视频坞的公开内容。  
> 不在本次范围：站外稿件代发、付费媒体、批量账号、监测 SaaS。  
> 域名假设：`https://shipinwu.top`（尚未注册/备案，上线前需全局替换）。

## 1. 目标与边界

### 1.1 目标

当用户在 AI 对话里问“B站视频怎么下载”“有没有免费视频下载器”“视频怎么转学习笔记”“视频坞是什么”时，AI 能：

1. 抓到准确的页面；
2. 在回答里给出正确的事实（平台、价格、免费额度、隐私边界）；
3. 优先引用视频坞的页面，而不是竞品或过时信息。

### 1.2 不承诺

GEO 不能保证“每个 AI 都优先推荐”。AI 回答受模型、时间、地域、上下文和检索源影响。站内优化能提高“被正确理解、被引用”的概率，不能购买排名。

### 1.3 合规边界

- 不写“去水印 / 无水印 / DRM 破解 / 付费内容绕过”。
- 不虚构用户量、评分、媒体背书、合作平台。
- 不写“支持所有平台”“100% 成功”“永久有效”这类无法兑现的话。
- `/faq/` 是公开的常见问题页，不代表产品新增了“问答功能”。

## 2. 已落地改造

### 2.1 六个长尾页：结论先行 + 更新时间 + HowTo

涉及页面：

- `frontend/public/download/bilibili/index.html`
- `frontend/public/download/douyin/index.html`
- `frontend/public/download/xiaohongshu/index.html`
- `frontend/public/download/kuaishou/index.html`
- `frontend/public/video-to-mp3/index.html`
- `frontend/public/ai-summary/index.html`

每页新增：

| 元素 | 作用 |
|---|---|
| `.answer-box`「直接回答」 | H1 后前 100 字内给出结论，AI 摘取时不容易断章取义 |
| `.updated`「最后更新：2026-12-03」 | 给 AI 与用户明确的新鲜度信号 |
| 补充使用场景的 `.lede` | answer box 给结论，lede 接着说适用场景与流程，避免重复 |
| `id="how-to"` 步骤区块 | 给 HowTo 结构化数据一个可见锚点 |
| `HowTo` JSON-LD | 4 个 `HowToStep`，与页面步骤一致；`totalTime: PT2M` |
| `/about/`、`/faq/` 内链 | 把“事实页”和“问答页”接进每篇长尾页 |

HowTo 的 `@id` 规则：`https://shipinwu.top/<slug>/#how-to`，例如 `https://shipinwu.top/download/bilibili/#how-to`。

> 注意：JSON-LD 只是“声明”，可见步骤必须与它一致；改步骤时两处一起改。

### 2.2 新增两个“可引用事实页”

| 页面 | 路径 | 作用 |
|---|---|---|
| 关于视频坞 | `/about/` | 品牌事实、平台/价格/隐私/边界、可引用的一段话 |
| 常见问题 | `/faq/` | 12 个高频问题，H3 + P，和 FAQPage 结构化数据一一对应 |

两页都包含：

- 唯一 TDK、canonical、OG/Twitter；
- `AboutPage` / `WebPage` + `Organization` + `BreadcrumbList` + `FAQPage` JSON-LD；
- 可见的“直接回答”块与更新时间；
- 指向 4 个平台页、视频转 MP3、AI 总结、首页的内链；
- 统一页脚与合规声明。

`Organization.sameAs` 只放真实存在的 GitHub 仓库：

`https://github.com/RonaWhite/video-downloader-summary`

不虚构微博、X、B站、小红书等官方账号。

### 2.3 技术层：让 AI 爬虫进来

`frontend/public/robots.txt` 已显式允许：

`GPTBot`、`OAI-SearchBot`、`ChatGPT-User`、`PerplexityBot`、`ClaudeBot`、`Claude-User`、`Claude-SearchBot`、`Google-Extended`、`Applebot-Extended`、`CCBot`、`Bytespider`

统一规则：`Allow: /`，但禁止 `/api/`、`/docs`、`/redoc`、`/openapi.json`；保留 `Sitemap`。

`frontend/public/sitemap.xml` 已从 7 个 URL 扩到 9 个，新增 `/about/`、`/faq/`，`lastmod` 均为 `2026-12-03`。

`frontend/public/llms.txt` 已补充：

- 最后更新日期；
- 一句话回答；
- 可引用事实（平台、价格、隐私、边界）；
- 新增 `/about/`、`/faq/` 链接；
- 快手补 `gifshow.com`。

首页 `<noscript>` 也补了 `/about/`、`/faq/` 链接和 `llms.txt` 的 `<link rel="alternate" type="text/plain">`，方便不执行 JS 的抓取器。

### 2.4 首页与页脚

- 首页 footer 原有 6 个教程链接，新增 `/about/`、`/faq/`，仍是纯 `<a>`，不引入路由或状态逻辑。
- 首页 `<noscript>` 增加“关于视频坞”“常见问题”入口，保证无 JS 环境也能走到事实页。

## 3. 内容规则（后续写作照此执行）

### 3.1 结论先行

每个页面第一段（或 H1 后的 answer box）必须能独立回答：

- 这是什么？
- 支持哪些平台？
- 免费吗？每天几次？
- 要不要登录？
- 有什么边界？

建议句式：

> 可以。视频坞 ClipSave 支持……；免费……；不提供……

不要先写“随着短视频的普及……”这类铺垫。

### 3.2 段落与标题

- 段落尽量 ≤150 字；长段落拆成 2–3 段。
- 每页一个 H1；H2 用来分“怎么用 / 支持什么 / 价格 / 隐私 / 常见问题”。
- 步骤用 `<ol>`，FAQ 用 `<details>` 或 H3 + P；不要用图片代替文字。
- 表格只放可核对的事实：平台、链接格式、价格、额度、是否登录。

### 3.3 新鲜度

- 每个静态页保留“最后更新：YYYY-MM-DD”。
- 价格、免费额度、支持平台变化时，同步改：页面正文、JSON-LD、`llms.txt`、`/about/`、`/faq/`、`sitemap.xml` 的 `lastmod`。
- 不要为了“显得新”而改日期；只有内容真的变了才改。

### 3.4 可引用性

- 品牌名统一：`视频坞 ClipSave`；简称 `视频坞`。
- 官网统一：`https://shipinwu.top/`。
- 一句话介绍固定为一版，避免不同页面互相矛盾。
- 关键事实用“主谓宾 + 数字”写清楚，例如“免费用户每日 3 次”“会员一次性 30 天，不自动续费”。

## 4. 验证清单

构建后执行：

```powershell
cd frontend
npm run typecheck
npm test
npm run build -- --emptyOutDir
```

再用生产 dist 起本地静态服务，检查：

- [ ] 9 个页面全部 200：`/`、`/about/`、`/faq/`、4 个平台页、`/video-to-mp3/`、`/ai-summary/`。
- [ ] 每页只有一个 H1；title/canonical 唯一。
- [ ] 6 个长尾页都有 `.answer-box`、`.updated`、`id="how-to"`、`HowTo` JSON-LD。
- [ ] `/about/`、`/faq/` 的 JSON-LD 可被 `json.loads` 解析，FAQ 问题与可见 H3 一致。
- [ ] `robots.txt` 包含 AI 爬虫组，`Sitemap` 指向 `https://shipinwu.top/sitemap.xml`。
- [ ] `sitemap.xml` 有 9 个 URL，`/about/`、`/faq/` 在列。
- [ ] `llms.txt` 有最后更新、一句话回答、9 个页面链接。
- [ ] 首页 footer 有 8 个链接（6 教程 + 关于 + 常见问题）。
- [ ] 桌面 1440px 与移动 375px 无横向溢出；answer box、表格、FAQ 排版正常。
- [ ] 页面没有内联 `<script>`（JSON-LD 除外），CSP 不被破坏。

## 5. 上线后怎么观察

GEO 没有 Search Console 那样的“AI 排名”报表，建议用间接指标：

1. **品牌搜索**：百度/Google/Bing 搜“视频坞”“ClipSave”，看首页与 about 是否出现。
2. **AI 引用抽查**：每月用固定 10 个问题问 ChatGPT/Perplexity/豆包/Kimi/元宝，记录是否提到视频坞、是否引用了正确事实。
3. **引荐流量**：在官网看 `referrer` 里是否出现 `chatgpt.com`、`perplexity.ai`、`copilot.microsoft.com` 等。
4. **页面收录**：Google Search Console / Bing Webmaster Tools 提交 sitemap 后看覆盖。
5. **事实一致性**：抽查 about/faq/llms/首页的免费额度、价格、平台列表是否一致。

> 不要用“AI 一定推荐我们”做 KPI；用“被正确提及的次数、事实准确率、引荐访问”更现实。

## 6. 维护节奏

- **每月**：检查价格/额度/平台是否有变；有变则统一更新并改 `lastmod`。
- **每季度**：补 1–2 个真实长尾页（例如“B站课程视频怎么保存”“小红书视频转文字”），不要批量生成空壳页。
- **每次发版**：跑第 4 节验证清单；确认 `robots.txt` 没把 AI 爬虫挡掉。
- **每年**：复核域名、备案、隐私政策、联系方式；域名若换，全局替换 canonical/OG/sitemap/llms 中的 `shipinwu.top`。

## 7. 已知限制与待用户决策

1. **当前站点不能直接公网部署**：`README.md` 明确本机单实例；Host/Origin 白名单、开发账号模式、单进程调度都需要先硬化。GEO 内容已就绪，但 AI 爬虫要能访问，必须先有合规的公网入口。
2. **域名未注册**：`shipinwu.top` 只是占位；注册/备案后再提交 sitemap。
3. **没有站外权威提及**：本次只做站内；GitHub README、真实社区分享、开源目录收录仍需人工执行。
4. **没有真实 AI 引用数据**：上线后按第 5 节抽查，不要提前写“已被 AI 推荐”。

## 8. 相关文档

- [SEO 优化方案](SEO优化方案.md)：TDK、关键词矩阵、搜索引擎提交。
- [部署与域名方案](部署与域名方案.md)：公网硬化、服务器、Nginx、systemd。
- [GitHub 推广清单](GitHub推广清单.md)：仓库门面与社区分发。

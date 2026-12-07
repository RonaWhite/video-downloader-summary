# 视频坞 ClipSave · SEO 优化方案

> 版本：2026-12-03  
> 范围：站内 SEO（TDK / Open Graph / JSON-LD / robots / sitemap / 分享图）、8 个静态长尾/事实页、GitHub 仓库推广、部署与域名规划。  
> 域名假设：`https://shipinwu.top`（暂定，注册与备案前不可提交搜索引擎；换域名时按本文第 6 节全局替换）。

## 1. 目标、边界与前置条件

### 1.1 目标

- 让「视频下载器」「B站 / 抖音 / 小红书 / 快手视频下载」「视频转 MP3」「AI 视频总结」等搜索词，能落到独立、可抓取、内容对得上的页面。
- 每个页面只服务一个主要搜索意图，避免多个页面互相抢同一个词。
- 分享到微信、QQ、Telegram、Discord、Slack 时有稳定的标题、描述和 1200×630 封面。
- 为 GitHub 仓库、文档和后续内容分发提供统一品牌与关键词基础。

### 1.2 不做的事

- 不承诺去水印、无水印、DRM 破解、付费内容绕过或会员破解；这些词不进入 TDK、正文、FAQ 或结构化数据。
- 不做预渲染 / SSR / 爬虫分流；首页仍是 React SPA，长尾内容由静态页承担。
- 不修改下载、解析、总结、账号、支付等业务逻辑；只改 `frontend/index.html`、`frontend/public/`、首页 footer 链接和文档。
- 不把当前本机版本直接暴露到公网。`README.md:207` 明确写明未实现公网运营所需的 TLS、访问控制与出站隔离；`CLIPSAVE_AUTH_DEVELOPMENT_MODE=1` 会拒绝非 loopback 绑定。

### 1.3 上线前置条件（硬门槛）

1. 域名完成注册、实名认证（如适用）与 DNS 解析。
2. HTTPS 证书可用，HTTP 301 到 HTTPS，apex / www 只保留一个规范主机。
3. 公网部署完成安全硬化：关闭开发账号模式、加访问控制与限流、隔离出站、配置备份与日志。
4. ICP 备案（若使用中国大陆服务器）完成；未备案不要解析到大陆机房。
5. 用真实浏览器确认 9 个页面 200、样式与图片可加载、移动端无横向滚动。

## 2. 关键词矩阵

### 2.1 核心词与意图

| 意图 | 主词 | 长尾词示例 | 落地页 |
|---|---|---|---|
| 通用下载 | 视频下载器、免费视频下载器 | 在线视频下载、视频保存到本地、视频下载工具 | `/` |
| B站 | B站视频下载、哔哩哔哩视频下载 | b23.tv 链接下载、B站视频保存 MP4、B站音频提取 MP3 | `/download/bilibili/` |
| 抖音 | 抖音视频下载 | 抖音分享链接下载、v.douyin.com 下载、抖音视频转 MP3 | `/download/douyin/` |
| 小红书 | 小红书视频下载 | xhslink 下载、小红书链接解析、小红书视频保存 | `/download/xiaohongshu/` |
| 快手 | 快手视频下载 | v.kuaishou.com 下载、快手分享链接解析、快手视频转 MP3 | `/download/kuaishou/` |
| 音频 | 视频转 MP3 | 视频提取音频、MP3 转换、B站音频提取、抖音音频下载 | `/video-to-mp3/` |
| AI 总结 | AI 视频总结 | 视频总结工具、视频转笔记、视频思维导图、B站视频总结 | `/ai-summary/` |
| 品牌 | 视频坞、ClipSave | 视频坞下载器、ClipSave 视频下载 | `/` |

### 2.2 用词纪律

- **统一用「视频下载」「保存」「提取音频」**，不用「破解」「无水印」「去水印」「付费视频免费下」。
- 平台名统一：B站 / 哔哩哔哩、抖音、小红书、快手；域名写全：`bilibili.com`、`b23.tv`、`douyin.com`、`v.douyin.com`、`xiaohongshu.com`、`xhslink.com`、`kuaishou.com`、`v.kuaishou.com`。
- 不写「支持所有平台」「永久有效」「100% 成功」这类无法兑现的绝对化表述。
- AI 总结只写已实现能力：字幕优先、音频转录回退、章节大纲、知识点、思维导图、原文搜索、Markdown / TXT / SRT / VTT 导出；**不写问答、不写视频画面理解**。

## 3. TDK 管理表

> 说明：标题按「页面名 - 产品名 | 核心介绍」组织，核心词前置；当前标题 36–43 个字符，未堆词。若后续要严格拉到鱼厂建议的 50–60 字符，优先在描述性后缀上扩展，不要重复关键词。

| 页面 | 路径 | Title | Description 要点 | Keywords | H1 |
|---|---|---|---|---|---|
| 首页 | `/` | 免费视频下载器 - 视频坞 ClipSave \| B站抖音小红书快手视频下载与AI总结 | 四平台解析、MP4/MP3、无需登录、不限次数、AI 总结每日 3 次 | 视频下载器、B站视频下载、抖音视频下载、小红书视频下载、快手视频下载、视频转MP3、AI视频总结、视频总结工具、视频坞、ClipSave | 喜欢的视频，一键存到本地。（`<noscript>` 另有一级标题作兜底） |
| B站 | `/download/bilibili/` | B站视频下载 - 保存MP4/MP3，无需登录 \| 视频坞 ClipSave | bilibili.com / b23.tv、源站实际画质、MP4 / MP3、步骤与 FAQ | B站视频下载、哔哩哔哩视频下载、bilibili下载、b23短链下载、B站视频保存MP4、B站音频提取MP3、视频坞 | B站视频下载：粘贴链接，保存 MP4 或 MP3 |
| 抖音 | `/download/douyin/` | 抖音视频下载 - 保存MP4/MP3，无需登录 \| 视频坞 ClipSave | douyin.com / v.douyin.com、访客会话、零用户 Cookie、MP4 / MP3 | 抖音视频下载、抖音视频保存、抖音分享链接下载、v.douyin.com下载、抖音视频转MP3、抖音MP4下载、视频坞 | 抖音视频下载：粘贴分享链接，保存 MP4 或 MP3 |
| 小红书 | `/download/xiaohongshu/` | 小红书视频下载 - 保存MP4/MP3，无需登录 \| 视频坞 ClipSave | xiaohongshu.com / xhslink.com / xhslink.cn、App 分享短链、MP4 / MP3 | 小红书视频下载、小红书视频保存、xhslink下载、小红书链接解析、小红书视频转MP3、小红书MP4下载、视频坞 | 小红书视频下载：粘贴分享链接，保存 MP4 或 MP3 |
| 快手 | `/download/kuaishou/` | 快手视频下载 - 保存MP4/MP3，无需登录 \| 视频坞 ClipSave | kuaishou.com / v.kuaishou.com / gifshow.com、分享页直链、MP4 / MP3 | 快手视频下载、快手视频保存、v.kuaishou.com下载、快手分享链接解析、快手视频转MP3、快手MP4下载、视频坞 | 快手视频下载：粘贴分享链接，保存 MP4 或 MP3 |
| 音频 | `/video-to-mp3/` | 视频转MP3 - 提取音频保存192kbps \| 视频坞 ClipSave | 四平台视频、仅音频、MP3 192kbps / 原始音频、免费不限次 | 视频转MP3、视频提取音频、MP3转换、B站音频提取、抖音音频下载、小红书音频、快手音频、视频坞 | 视频转 MP3：粘贴视频链接，只保留音频 |
| AI 总结 | `/ai-summary/` | AI视频总结 - 视频转学习笔记与思维导图 \| 视频坞 ClipSave | 下载后总结、章节大纲、思维导图、原文、Markdown/TXT/SRT/VTT、每日 3 次 | AI视频总结、视频总结工具、视频转笔记、视频思维导图、B站视频总结、抖音视频总结、学习笔记、视频坞 | AI 视频总结：把长视频变成可检索的学习笔记 |
| 关于 | `/about/` | 关于视频坞 ClipSave - 免费视频下载与 AI 学习总结工具 | 本机优先、四平台、免费额度、隐私边界、可引用的一段话 | 视频坞、ClipSave 是什么、免费视频下载器、AI 视频总结工具、本机视频下载 | 关于视频坞 ClipSave |
| 常见问题 | `/faq/` | 常见问题 - 视频坞 ClipSave 视频下载与 AI 总结 FAQ | 免费吗、支持平台、AI 总结怎么用、额度、隐私、去水印边界 | 视频坞常见问题、ClipSave FAQ、视频下载常见问题、AI视频总结怎么用、视频下载免费吗 | 视频坞常见问题 |

### 3.1 标题与描述维护规则

1. 改标题前先查该页当前排名词，避免把已有排名词删掉。
2. 一页只保留一个 H1；H2 用来分步骤、格式、合规、FAQ。
3. 描述必须和页面首屏一致，不写页面没有的功能；每页描述不重复。
4. 新增页面必须同时更新 `sitemap.xml`、`llms.txt`、相关页的内链和 footer。
5. 关键词表只作写作参考，不追求密度；正文自然出现即可。

## 4. 已落地清单

### 4.1 首页 head

`frontend/index.html` 已包含：

- charset、viewport、color-scheme、theme-color、format-detection、applicable-device。
- title、description、keywords、robots、googlebot。
- canonical `https://shipinwu.top/`、`hreflang="zh-Hans"`。
- Open Graph：type、site_name、locale、title、description、url、image、image:type、width 1200、height 630、alt。
- Twitter Card：summary_large_image、title、description、image、image:alt。
- favicon（内联 SVG）、apple-touch-icon。
- JSON-LD：`Organization`、`WebSite`、`WebPage`、`SoftwareApplication`，统一 `@id` 基于 `https://shipinwu.top/`。
- `<noscript>`：H1、产品介绍、功能列表、5 条 FAQ、8 个长尾/事实页链接。
- 保留 `#root` 与 `/src/main.tsx`，不改 React 启动逻辑。

### 4.2 静态文件

| 文件 | 作用 |
|---|---|
| `frontend/public/robots.txt` | 允许抓取页面，禁止 `/api/`、`/docs`、`/redoc`、`/openapi.json`，声明 sitemap |
| `frontend/public/sitemap.xml` | 9 个 URL，`lastmod` 2026-12-03，绝对地址 |
| `frontend/public/llms.txt` | 给 AI 搜索 / 代理工具的产品说明、能力边界、页面列表 |
| `frontend/public/seo.css` | 8 个静态页共享样式，暖陶土橙品牌、响应式、FAQ、步骤、内链 |
| `frontend/public/og-cover.png` | 1200×630 分享封面 |
| `frontend/public/apple-touch-icon.png` | 180×180 图标 |
| `frontend/public/download/bilibili/index.html` | B站长尾页 |
| `frontend/public/download/douyin/index.html` | 抖音长尾页 |
| `frontend/public/download/xiaohongshu/index.html` | 小红书长尾页 |
| `frontend/public/download/kuaishou/index.html` | 快手长尾页 |
| `frontend/public/video-to-mp3/index.html` | 视频转 MP3 长尾页 |
| `frontend/public/ai-summary/index.html` | AI 视频总结长尾页 |
| `frontend/public/about/index.html` | 品牌事实页：平台、价格、隐私、边界、可引用描述 |
| `frontend/public/faq/index.html` | 常见问题中心：12 个高频问题 + FAQPage |
| `docs/assets/github-social.png` | GitHub 仓库社交预览图 1280×640 |

### 4.3 内链与入口

- 8 个静态页顶部导航互相链接，页脚再列一次；每页“相关工具”链接其余页面 + 首页。
- 首页 footer 增加 8 个纯 `<a>` 入口（`frontend/src/App.tsx`），样式在 `frontend/src/styles.css` 的 `.footer-links`；不改任何事件、状态或 API。
- 静态页 CTA 指向 `/#workbench`，回到首页工作台。

### 4.4 静态页技术约束

- 后端 `backend/app/api.py:498-499` 用 `StaticFiles(directory=FRONTEND_DIST, html=True)` 挂到 `/`，所以 `frontend/public/download/bilibili/index.html` 会以 `/download/bilibili/` 访问。
- CSP 在 `backend/app/api.py:311-316`：`script-src 'self'`，静态页**不能写内联脚本**；样式可用 `/seo.css`（`style-src 'self' 'unsafe-inline'` 允许内联样式，但本方案仍统一外链）。
- JSON-LD 是 `application/ld+json` 非执行脚本，不受 `script-src` 限制。
- 图片全部本地：`/og-cover.png`、`/apple-touch-icon.png`；不引第三方字体、统计或 CDN，避免 CSP 和隐私问题。

## 5. 构建、发布与验证

### 5.1 本地构建

```powershell
cd E:\video-downloader-summary\frontend
npm run typecheck
npm test
npm run build
```

构建输出在 `E:\Codex产物\视频下载与总结器\frontend-dist`。Vite 会把 `frontend/public/` 原样复制到输出根目录。

### 5.2 验证清单

- [ ] `dist/index.html` 含完整 TDK、OG、JSON-LD。
- [ ] `dist/robots.txt`、`dist/sitemap.xml`、`dist/llms.txt`、`dist/og-cover.png`、`dist/apple-touch-icon.png` 存在。
- [ ] `dist/download/bilibili/index.html` 等 8 个文件存在。
- [ ] 启动本机服务后，依次访问 `/`、`/download/bilibili/`、`/download/douyin/`、`/download/xiaohongshu/`、`/download/kuaishou/`、`/video-to-mp3/`、`/ai-summary/`，均 200。
- [ ] 页面无内联 `<script>`（JSON-LD 除外），无控制台 CSP 报错。
- [ ] 375px、768px、1440px 无横向滚动；导航可换行。
- [ ] 首页 footer 8 个链接可点，不触发 React 报错。
- [ ] 用 [Rich Results Test](https://search.google.com/test/rich-results) 或 Schema Markup Validator 检查 JSON-LD 无错误。
- [ ] 用微信 / Telegram 发链接，确认分享卡片标题、描述、封面正常。

### 5.3 本地访问静态页的注意点

Vite dev server 对 `public/` 的目录索引行为与生产 `StaticFiles(html=True)` 不完全一致。验收静态页时优先用生产构建 + FastAPI 服务，或直接用 `python -m http.server` 指向 `frontend/public` 做纯静态检查；不要因为 `npm run dev` 下 `/download/bilibili/` 回退到 SPA 就判定生产 404。

## 6. 域名上线替换清单

当前所有绝对 URL 使用 `https://shipinwu.top`。域名确定后，按下面顺序一次性替换，避免 canonical / OG / sitemap 不一致。

### 6.1 先定规范主机

- 二选一：`https://shipinwu.top`（apex）或 `https://www.shipinwu.top`（www）。
- 另一个主机 301 到规范主机；不要两个都返回 200。
- 全站 canonical、OG、JSON-LD、sitemap、robots 只使用规范主机。

### 6.2 替换范围

```powershell
cd E:\video-downloader-summary
rg -l "shipinwu\.cn" frontend docs README.md
```

必须检查：

- `frontend/index.html`：canonical、hreflang、og:url、og:image、twitter:image、JSON-LD 的 `@id` / `url` / `logo` / `sameAs`。
- `frontend/public/*/index.html`：canonical、og:url、og:image、twitter:image、JSON-LD 的 `@id` / `url` / breadcrumb item。
- `frontend/public/robots.txt`：Sitemap 地址。
- `frontend/public/sitemap.xml`：全部 `<loc>`。
- `frontend/public/llms.txt`：页面列表和站点地址。
- `README.md`、`docs/*.md`：部署说明与示例。

### 6.3 服务端配置

- `CLIPSAVE_EXTRA_ORIGINS`：加入正式站点 Origin（如 `https://shipinwu.top`），否则跨域校验可能拒绝。
- `CLIPSAVE_BILLING_BASE`：设为正式站点地址，保证 Stripe 回跳正确。
- 反向代理：只暴露 443，FastAPI 监听 127.0.0.1 或内网；配置 HSTS、gzip/brotli、静态资源缓存。
- 确认 `/api/`、`/docs`、`/redoc`、`/openapi.json` 不需要对公网开放；`robots.txt` 已屏蔽，但生产环境仍建议在网关层限制。

### 6.4 上线后立刻做

1. `curl -I https://<域名>/`、`/robots.txt`、`/sitemap.xml`、`/og-cover.png` 全部 200，Content-Type 正确。
2. 浏览器无痕打开 9 个页面，确认 canonical 是规范主机、没有混合内容。
3. 用 `site:<域名>` 在 Google / Bing 检查收录从 0 开始增长。
4. 提交 sitemap 后再观察 48–72 小时，不要反复改 URL。

## 7. 搜索引擎提交步骤

### 7.1 Google Search Console

1. 添加「域名」资源，用 DNS TXT 验证（推荐，覆盖 apex 与 www）。
2. 提交 `https://<域名>/sitemap.xml`。
3. 对 9 个 URL 逐个「网址检查」→「请求编入索引」；首页优先。
4. 检查「网页体验」与「富媒体搜索结果」，确认 SoftwareApplication / FAQPage 无错误。
5. 观察「效果」报告：查询词、页面、点击率、平均排名；前 28 天不要频繁改 TDK。

### 7.2 Bing Webmaster Tools

1. 从 Google Search Console 导入站点，或手动验证。
2. 提交 sitemap；开启 IndexNow（可选，需在站点根目录放 key 文件）。
3. 检查 `site:shipinwu.top` 与「URL 检查」。

### 7.3 百度搜索资源平台

1. 添加站点，选 HTML 标签 / 文件 / CNAME 验证。
2. 提交 sitemap；如支持，开启「主动推送」。
3. 中国大陆服务器需先完成 ICP 备案；海外服务器百度抓取可能较慢，但仍可提交。
4. 百度对 JS 渲染较弱，长尾流量主要靠 8 个静态页；首页 noscript 只作兜底。

### 7.4 360 / 搜狗

- 分别注册站长平台，验证站点，提交 `sitemap.xml`。
- 360 与搜狗对静态 HTML 友好；保持 sitemap 的 `lastmod` 真实，不要每次构建都改日期。

### 7.5 提交节奏

- 第 1 天：Google + Bing + 百度 + 360 + 搜狗全部提交。
- 第 1 周：只修 404、canonical、CSP 等硬错误，不改标题。
- 第 2–4 周：看展现与点击，挑有展现无点击的页面改 description。
- 第 2 个月：按真实查询词补 FAQ 或新长尾页，不批量生成空页。

## 8. 监测与迭代

### 8.1 每周看

- Google / Bing / 百度的展现量、点击量、CTR、平均排名。
- 9 个页面的索引状态；是否出现「已发现但未编入索引」。
- 服务器 404 / 500 日志；`/api/` 是否被误抓。
- 品牌词「视频坞」「ClipSave」的搜索量变化。

### 8.2 每月看

- 哪些查询词带来点击，落到哪个页面；是否出现关键词 cannibalization（两个页面抢同一词）。
- 内链点击：首页 footer → 长尾页 → 回首页工作台的路径。
- 分享卡片：微信 / Telegram / Discord 的实际预览。
- Core Web Vitals：LCP、CLS、INP；静态页应明显快于首页 SPA。

### 8.3 内容迭代优先级

1. 有展现、无点击：改 title / description，不动正文。
2. 有排名、跳出高：补首屏步骤、截图、FAQ，检查是否答非所问。
3. 完全没展现：检查是否被索引、是否有内链、是否与现有页重复。
4. 新词：先加到现有页 FAQ；只有当意图明显不同才新建页面。

## 9. 内容路线图（建议，不一次做完）

| 优先级 | 页面 / 内容 | 目标词 | 备注 |
|---|---|---|---|
| P0 | 现有 9 页 | 核心词 | 先让收录与排名稳定 |
| P1 | B站视频转 MP3 | B站音频提取、B站视频转音频 | 可与 `/video-to-mp3/` 合并，避免重复 |
| P1 | 抖音视频保存到手机 | 抖音视频保存、抖音下载到相册 | 移动端步骤为主 |
| P1 | 小红书视频保存到相册 | 小红书视频保存、小红书下载 | 强调 App 分享短链 |
| P2 | 快手视频下载教程 | 快手视频下载、快手保存 | 与现有页差异化 |
| P2 | AI 总结 B站课程 | B站课程总结、网课笔记 | 需要真实使用场景，不写虚假案例 |
| P2 | 字幕导出 SRT / VTT | 视频字幕导出、SRT 字幕 | 可并入 AI 总结页 |
| P3 | 工具对比 / 选型 | 视频下载工具对比 | 只做客观维度，不贬低竞品 |

**不要做**：批量生成「XX视频下载」空页、同一内容换标题、隐藏关键词、 doorway page。这些会触发搜索引擎低质判定。

## 10. 风险与合规

| 风险 | 影响 | 应对 |
|---|---|---|
| 域名未注册就提交 | canonical / sitemap 全部失效 | 上线前统一替换，未上线不提交 |
| 当前本机版直接公网暴露 | 无 TLS / 访问控制 / 出站隔离，安全风险高 | 先做第 1.3 节硬化，再谈 SEO |
| 大陆服务器未备案 | 无法稳定访问，百度收录受阻 | 先备案或选择合规海外节点 |
| 平台版权 / 服务条款 | 投诉、下架、法律风险 | 只写「保存有权内容」，不提供去水印 / 破解 |
| 功能文案超前 | 用户投诉、搜索引擎判定低质 | 只写已实现能力；问答、画面理解不写 |
| 首页 SPA 内容少 | 首页核心词排名弱 | 静态长尾页承担；后续再评估预渲染 |
| 标题 / 描述频繁改 | 排名波动、索引重算 | 上线后 28 天观察期，不频繁改 |

## 11. 验收清单

- [ ] 9 个页面均有唯一 title、description、canonical、H1。
- [ ] 每页 OG / Twitter 完整，`og:image` 为 1200×630 绝对 URL。
- [ ] 首页 JSON-LD 通过 Rich Results Test；8 个静态页的结构化数据无错误。
- [ ] `robots.txt` 不屏蔽 CSS / 图片 / 静态页，只屏蔽 `/api/` 与文档端点。
- [ ] `sitemap.xml` 9 个 URL 与页面一致，`lastmod` 真实。
- [ ] 首页 footer 8 个入口可点，移动端不溢出。
- [ ] 静态页无内联脚本，CSP 无报错。
- [ ] 构建产物包含全部 public 文件。
- [ ] README 的会员状态、部署边界与代码一致。
- [ ] 上线后 9 个 URL 全部 200，HTTPS 无混合内容。

---

## 附：相关文档

- [部署与域名方案](部署与域名方案.md)
- [GitHub 推广清单](GitHub推广清单.md)
- [需求分析](需求分析.md)
- [验收报告](验收报告.md)

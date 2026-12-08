# 视频坞 ClipSave

> 喜欢的视频，一键存到本地。

![视频坞 ClipSave：免费视频下载器与 AI 学习总结](docs/assets/github-social.png)

[快速开始](#快速开始) · [功能](#特性) · [AI 总结](#学习总结) · [平台支持](#平台支持) · [部署边界](#免责声明) · [文档](#文档)

**在线体验：<https://shipinwu.top>**（家里电脑 + Cloudflare Tunnel 的公网试用形态，本机不常开时可能打不开）

基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的多平台视频下载 Web 应用：浏览器里粘贴链接，选择画质或音频，下载到自己的电脑。中文界面、任务可取消/重试、刷新不丢历史，**不读取也不使用任何源视频平台的用户登录 Cookie**。视频下载永久免费；学习总结优先复用平台字幕，无可用字幕时使用 DeepSeek 云端转写与 WhisperX 本机对齐，再由 DeepSeek 生成笔记，API 费用由本机配置的账号承担。会员 ¥14.99 一次性开通 30 天、不自动续费：国内走爱发电（微信/支付宝），海外可配 Stripe；都未配置时使用本地演示收银台。

> **当前状态（2026-12-07）**：下载、学习总结、账号、¥14.99 双通道会员均已可用；已用 `shipinwu.top` + Cloudflare Tunnel 跑通公网访问，并补上三层防刷（全站每日 AI 预算封顶、总结必须登录、Cloudflare 按 IP 限流）。仍是单机单实例的公网试用，不是正式运营。

## 界面

![首页：粘贴链接即可解析下载](docs/assets/screenshot-home.png)

![学习笔记：左侧回看原视频，右侧按章节读笔记](docs/assets/screenshot-notes.png)

![思维导图：章节与知识点自动成图，可导出 PNG / SVG](docs/assets/screenshot-mindmap.png)

![会员：¥14.99 一次性 30 天，不自动续费](docs/assets/screenshot-membership.png)

## 特性

- **单视频工作流**：粘贴链接 → 解析标题/作者/时长/实际可用画质 → 选择档位 → 下载 → 保存。
- **画质与音频**：源站实际提供的多档视频（按高度收敛，最多 6 档）、原始音频（不二次压缩）、MP3 192kbps。
- **任务中心**：排队、下载、后处理、完成、失败、取消；支持取消、重试、删除、刷新恢复。
- **严格成功判定**：进程正常退出 + 成品位于任务目录 + FFprobe 校验通过，才标记成功。
- **安全边界**：域名白名单、服务端生成全部下载参数、会话隔离、Host/Origin 校验、无 shell 拼接。
- **健康检查**：`GET /api/health` 会检查 yt-dlp / FFmpeg / FFprobe / 浏览器引擎 / 数据目录 / 磁盘；界面平时不显示运行状态，只在服务连不上时提示「服务未连接」。
- **本地账号**：邮箱 + 密码注册/登录/退出，`scrypt` 加盐哈希、HttpOnly 会话。本机开发模式用站内信箱完成邮箱验证与找回（不发真实邮件）；公网试用模式可注册/登录/退出，但暂不提供邮箱验证与找回密码。注册或登录时只认领**本浏览器**尚未归属账号的匿名历史，其他账号的历史不动。详见 [账号基础设计](docs/账号基础设计.md)。
- **每日免费额度**：免费用户每天可生成 3 次学习总结，平台字幕与云端转写路线都计次；提交时预占、失败或取消自动退还，重试算新的一次。视频下载不限次数、不占额度。额度按身份（匿名浏览器或登录账号）计算，登录认领历史时一并认领当天已用次数。管理员可用 `CLIPSAVE_SUMMARY_FREE_DAILY` 调整或设为 0 关闭限制。
- **会员购买（爱发电 / Stripe）**：一次性买 30 天、不自动续费，开通后学习总结不限次数；视频下载始终免费。国内默认走爱发电（微信/支付宝），海外可配置 Stripe 托管收银台；两者都不接触你的支付账号或卡号。什么都没配置时自动进入**本地演示收银台**，不联网、不扣款也能把全流程走通。接入步骤见 [会员与支付接入](docs/会员与Stripe接入.md)。
- **独特界面**：暖陶土橙 + 琥珀金的媒体工作台，下载历史全宽分页、学习页左右对照，已检查 320–1920px 的代表性窗口。

## 学习总结

下载完成后点击「生成学习总结」，确认云端处理后得到概览、章节大纲、带原文依据的知识点和原文，并可切换成可缩放、可折叠的思维导图。支持搜索全部原文、回听/回看、Markdown/TXT 笔记、TXT 纯文字原文及 SRT/VTT 时间轴字幕导出。根据平台字幕或音频转录总结，不声称理解 PPT、代码或其他视频画面。

- 直接处理已下载的视频或音频，总结模块与源平台无关。
- 解析成功后展示封面、播放/点赞/评论数、发布时间、简介与标签；封面由本机服务代理拉取并缓存，浏览器不直接访问源站，CSP 保持 `img-src 'self'`。
- 桌面学习页左侧播放、右侧阅读，三个内容标签（学习笔记 / 思维导图 / 转录原文）常驻；「学习笔记」内按章节组织，概览、章节大纲与逐条要点合成一棵树，不属于任何章节的要点单列「延伸概念」。历史笔记可收起，宽屏可固定。原文可选择跟随播放，手动阅读时暂停跟随。
- 思维导图复用已有章节与知识点（同样按章节归并）在前端拼成 Markdown 渲染（markmap，MIT），默认只展开到章节一层，按需懒加载，不产生额外 AI 调用。
- 播放失败可重试原文件或按需生成本地 H.264/AAC 兼容预览；纯音频资料可关联同一来源、时长一致的已有视频，无需重复付费总结。
- 下载页解析成功后自动收起介绍和链接输入；“更换链接”展开输入，格式按视频/仅音频分类。
- WhisperX 和 pySBD 提供时间对齐与分句；复用 BiliNote 分块和笔记模板，详见 [第三方声明](THIRD_PARTY_NOTICES.md)。
- 优先使用 yt-dlp 获取并缓存的平台字幕，排除弹幕，保留原始字幕条目的时间戳，不按比例编造逐句时间。字幕路线不提取音频、不调用 ASR 或 WhisperX，无需本机对齐模型；总结仍有 API 费用。
- 无字幕、需要登录、超时或校验失败时，开始前展示语音识别回退和费用估算；该路线必须先准备本机模型。对齐有缺失时明确标注，字幕不导出猜测时间。
- 已确认的字幕输入会冻结保存，重试不会悄悄改走付费转写；旧笔记及成功付费转录保持原路线。详见 [字幕优先实现](docs/字幕优先实现.md)。
- 可取消、重试、刷新恢复；成功的转写和对齐步骤在重试时复用。
- 一次总结只加载一次本机对齐模型（常驻会话），转写与对齐流水线并行、笔记分块并发生成；网络不可用时按小分块重试。单次对齐会话常驻内存，空闲内存不足时会自动降级。
- 笔记与转录长期保存；关联的学习媒体随笔记保留，不受下载区默认 24 小时清理影响。可在“任务详情与资料管理”移除媒体关联，之后恢复普通过期清理。浏览器会话丢失不会自动找回，请及时导出。
- 默认最长 4 小时、单总结费用预留上限 5 元。预留不等于实际账单。

## 快速开始

Windows 启动（全部新运行数据、模型和临时文件写入 E 盘）：

```powershell
# 仅语音识别回退路线需要：首次准备 CPU 对齐环境及中英文模型，需要数 GB 空间
# 只用平台字幕时可跳过这一步
.\Prepare-Alignment.ps1
# 在本机进程设置 DEEPSEEK_API_KEY，或使用本机已配置的 Windows DPAPI 加密凭证
.\Start-ClipSave.ps1
# 若原服务占用默认端口，可使用 -Port 8766
```

只想让朋友远程试用：按 [部署与域名方案](docs/部署与域名方案.md) 第 12 节配置 Cloudflare Tunnel，然后运行：

```powershell
.\Start-ClipSave-Public.ps1 -Port 8765 -PublicHosts "你的域名"
```

它会以公网账号模式启动（`CLIPSAVE_AUTH_DEVELOPMENT_MODE=0`、Host/Origin 白名单、Secure Cookie、每浏览器并发上限、总结必须登录、全站每日 AI 预算封顶）。朋友通过 `https://你的域名` 访问；本地开发仍用 `Start-ClipSave.ps1`。想进一步收紧，可在 Cloudflare Zero Trust 加一层邮箱 PIN 的 Access 策略。

生产前端构建输出：`E:\Codex产物\视频下载与总结器\frontend-dist`。

默认运行数据：`E:\Codex产物\视频下载与总结器\runtime`；对齐环境：同用途目录的 `alignment-env`；模型：`E:\Codex产物\模型缓存\视频总结对齐`。不自动搬动原有 C 盘历史库。

## 平台支持

| 平台 | 域名 | 状态 |
|---|---|---|
| 哔哩哔哩 | `bilibili.com`、`b23.tv` | 已实测通过 |
| 抖音 | `douyin.com`、`v.douyin.com`、`iesdouyin.com` | 已实测通过（访客浏览器会话，零用户 Cookie） |
| 小红书 | `xiaohongshu.com`、`xhslink.com`、`xhslink.cn` | 已实测通过（App 分享短链，零用户 Cookie） |
| 快手 | `kuaishou.com`、`v.kuaishou.com`、`gifshow.com` | 已实测通过（分享页直链，零用户 Cookie） |

其他 yt-dlp 支持的平台不在首期白名单内，输入会被明确拒绝。详见 [验收报告](docs/验收报告.md)。

## 架构

```text
React 19 + Vite ──HTTP/SSE──▶ FastAPI ──▶ 单调度线程 ──▶ 独立 Python Worker
                                  │                          │
                                  ├─ SQLite (WAL)            ├─ yt-dlp
                                  ├─ 会话 Cookie             ├─ FFmpeg / FFprobe
                                  └─ 静态托管 dist           └─ 抖音/快手官方插件（Playwright 访客会话 / SSR 直链）
```

设计细节、数据契约与扩展指引见 [方案设计文档](docs/方案设计.md)。

## 快速开始

### 环境要求

- Windows 10/11（当前主要验证平台）；Linux/macOS 未实测
- Python 3.11+
- Node.js 20+
- FFmpeg / FFprobe（需在 `PATH` 中）
- Chrome 或 Edge（抖音解析需要；也可用 `playwright install chromium` 回退）

### 安装

```powershell
git clone https://github.com/RonaWhite/video-downloader-summary.git
cd video-downloader-summary

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.lock

cd frontend
npm install
npm run build
cd ..
```

### 启动

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.main
```

浏览器打开 <http://127.0.0.1:8765>。

### 开发模式

```powershell
# 终端 1：后端
cd backend
..\.venv\Scripts\python.exe -m app.main

# 终端 2：前端（5173，/api 代理到 8765）
cd frontend
npm run dev
```

### 公网试用（Cloudflare Tunnel）

只给朋友试用时，不需要买服务器：本机跑服务，Cloudflare Tunnel 把 `https://你的域名` 转发到 `127.0.0.1:8765`。**先读 [部署与域名方案](docs/部署与域名方案.md) 第 12 节**，最短流程：

```powershell
# 1. 安装并登录 cloudflared（只需一次）
winget install --id Cloudflare.cloudflared
cloudflared tunnel login

# 2. 建隧道、绑域名（示例域名 shipinwu.top）
cloudflared tunnel create clipsave
cloudflared tunnel route dns clipsave shipinwu.top

# 3. 公网模式启动（不要用开发模式）
.\Start-ClipSave-Public.ps1 -Port 8765 -PublicHosts shipinwu.top
```

`Start-ClipSave-Public.ps1` 会设置 `CLIPSAVE_AUTH_DEVELOPMENT_MODE=0`、`CLIPSAVE_PUBLIC_HOSTS`、`CLIPSAVE_TRUST_PROXY_HEADERS=1`，并默认打开 `CLIPSAVE_SUMMARY_REQUIRES_LOGIN=1` 与 `CLIPSAVE_SUMMARY_DAILY_BUDGET=3.0`。公网模式仍可注册/登录/购买会员，但**站内信箱、邮箱验证和找回密码会关闭**（当前没有真实邮件服务）；开发调试请继续用 `Start-ClipSave.ps1`。

公网防刷做了三层，缺一层都不算完整：

1. **全站每日 AI 预算封顶**（`CLIPSAVE_SUMMARY_DAILY_BUDGET`，默认 3 元）：按天累计所有身份的 DeepSeek 花费，到顶后当天不再接新的转写/总结请求，明天自动恢复。这是兜住「换 Cookie 绕开个人额度」的最后一道闸。
2. **总结必须登录**（`CLIPSAVE_SUMMARY_REQUIRES_LOGIN=1`）：视频下载仍免登录，AI 总结要求先注册账号，配合每日 3 次额度与 IP 限流。
3. **Cloudflare 免费版 Rate Limiting**：在 Cloudflare 面板给 `/api/summaries` 加一条按 IP 的限流规则（例如 10 次/分钟，超限 429）。这一步在 Cloudflare 后台做，不在代码里。

> 这是「公网试用」形态，不是正式运营：本机需保持开机，家庭上行带宽有限，真实邮件、出站访问隔离、全局监控等 P1 项仍未做。Cloudflare 服务条款不把其带宽当视频 CDN 用，本项目下载流量最终走各平台源站，风险较低但不承诺大规模免费容忍。

### 登录后自动恢复服务

电脑重启后不用手动开终端，登录 Windows 桌面就会自动把后端和隧道拉起来：

```powershell
.\Install-ClipSave-Autostart.ps1              # 装开机自启（不需要管理员）
.\Install-ClipSave-Autostart.ps1 -Uninstall   # 取消开机自启
.\Show-ClipSave-Status.ps1                    # 看后端 / 隧道 / 公网是否在跑
.\Show-ClipSave-Status.ps1 -Stop              # 手动停掉后端和隧道
```

安装脚本往当前用户的启动文件夹写一个 `ClipSave-Autostart.vbs`，登录后立刻跑一次启动脚本。VBS 是为了让拉起的 PowerShell 完全隐藏，否则登录时会闪一个黑框；它的内容必须是纯 ASCII，Windows Script Host 读不了带 BOM 的中文。

`Start-ClipSave-Boot.ps1` 是实际执行体，幂等：端口已在监听就跳过、隧道已在跑就跳过（只认 `tunnel run clipsave` 这条命令行，不会误伤机器上其它 cloudflared），并用 `Local\ClipSaveBoot` 互斥量防止重复启动两份。日志默认写在 `work\boot.log`。

> 别用 `Start-Process` 在终端里手动拉起后端/隧道当作长期运行：那样它们是该终端的子进程，终端或宿主程序一退就被一起清掉（2026-12-08 站点掉线就是这种情况——重启 DSH 把从它会话里起的后端和隧道带走了，而登录自启只在登录时触发，不会补）。要长期运行就执行 `.\Start-ClipSave-Boot.ps1`，它拉起的两层进程都不挂在任何终端下。

> 也**不要**用「每 N 分钟跑一次」的计划任务做巡检：Windows 每次触发都会在桌面上闪一个控制台窗口，用户会明确反感（2026-12-08 试用过 5 分钟看门狗，已按反馈移除）。真要做静默巡检，得让任务动作走 `wscript.exe <某个 .vbs>` 包一层，而不是直接调 `powershell.exe`。

换机器部署时路径不用改代码，用参数覆盖即可（默认值是本机布局）：

```powershell
.\Start-ClipSave-Boot.ps1 -WorkDir 'D:\clipsave-work' -CloudflaredDir 'C:\cloudflared'
.\Show-ClipSave-Status.ps1 -WorkDir 'D:\clipsave-work'
```

`-WorkDir` 是日志与运行数据目录，`-CloudflaredDir` 是 `cloudflared.exe` 和 `config.yml` 所在目录，两者都要指到你自己机器上的位置。

**限制**：只能在「用户登录 Windows 之后」启动，因为 `secrets\*.dpapi` 用 DPAPI 的当前用户范围加密，换个身份解不开。要真正开机即起（登录界面就能访问）得改成 Windows 服务并用 `-LocalMachine` 范围重新加密凭证——那等于把密钥暴露给整台机器上的任何账户，所以没有默认这么做。另外电脑睡眠/休眠期间站点同样是断的；隧道冷启动后大约需要 1 分钟才会恢复访问，期间 502 属正常。站点打不开时先跑 `.\Show-ClipSave-Status.ps1` 看是哪一段断了，`-Stop` 之后再跑一次 `.\Start-ClipSave-Boot.ps1` 即可。

## 配置

所有安全参数只从环境变量读取；`Start-ClipSave.ps1` 会在变量未设置时，用当前 Windows 用户的 DPAPI 解密 `secrets\*.dpapi` 后加载，不覆盖你显式设置的值。前端无法提交这些参数。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `CLIPSAVE_HOST` | `127.0.0.1` | 监听地址 |
| `CLIPSAVE_PORT` | `8765` | 监听端口 |
| `CLIPSAVE_DATA_DIR` | Windows 有 E 盘产物目录时使用 E 盘；其他环境使用原默认目录 | 数据库、媒体、工作目录、日志 |
| `CLIPSAVE_PROXY` | 空 | 出站代理（仅管理员配置） |
| `CLIPSAVE_ANALYZE_CONCURRENCY` | `2` | 解析并发 |
| `CLIPSAVE_DOWNLOAD_CONCURRENCY` | `2` | 下载并发 |
| `CLIPSAVE_QUEUE_LIMIT` | `20` | 队列上限 |
| `CLIPSAVE_MAX_BYTES` | `1073741824` | 单任务成品上限（1 GiB） |
| `CLIPSAVE_ANALYZE_TIMEOUT` | `60` | 解析超时（秒） |
| `CLIPSAVE_JOB_TIMEOUT` | `1800` | 任务超时（秒） |
| `CLIPSAVE_RETENTION_HOURS` | `24` | 产物保留（小时） |
| `CLIPSAVE_EXTRA_ORIGINS` | 空 | 额外允许的 Origin（逗号分隔） |
| `CLIPSAVE_BROWSER_CHANNEL` | 空 | 抖音插件浏览器通道（`chrome` / `msedge`） |
| `CLIPSAVE_AUTH_DEVELOPMENT_MODE` | `1` | 本地开发账号模式：站内信箱可用，且只允许 loopback。公网试用必须设为 `0`，同时配置 `CLIPSAVE_PUBLIC_HOSTS` |
| `CLIPSAVE_PUBLIC_HOSTS` | 空 | 公网域名白名单（逗号分隔，如 `shipinwu.top,www.shipinwu.top`）；公网模式必填，自动放行 `https://` Origin |
| `CLIPSAVE_TRUST_PROXY_HEADERS` | `0` | 设为 `1` 时信任 `X-Forwarded-For` / `X-Forwarded-Proto`；只在 Cloudflare Tunnel / 反向代理后面开启 |
| `CLIPSAVE_ANONYMOUS_JOB_LIMIT` | `2` | 同一浏览器同时进行的下载任务上限（公网防滥用） |
| `CLIPSAVE_ANONYMOUS_ANALYSIS_LIMIT` | `4` | 同一浏览器同时进行的解析上限（公网防滥用） |
| `CLIPSAVE_SUMMARY_FREE_DAILY` | `3` | 每个身份每天免费生成学习总结的次数；`0` 表示不限次 |
| `CLIPSAVE_SUMMARY_DAILY_BUDGET` | `3.0` | 全站每天最多花在 DeepSeek 上的金额（元），跨身份跨任务累计；`0` 表示不封顶。公网试用的最后一道闸 |
| `CLIPSAVE_SUMMARY_REQUIRES_LOGIN` | `0` | 设为 `1` 时，未登录不能提交学习总结（视频下载不受影响）。公网脚本默认开启 |
| `CLIPSAVE_NOTE_MEDIA_TOTAL_GB` | `20` | 笔记关联的学习资料最多占多少 GB；超了就从最久没动过的笔记开始释放音视频（笔记文字保留）。`0` 表示不限制。下载成品本身仍按 `CLIPSAVE_RETENTION_HOURS` 清理 |
| `AFDIAN_USER_ID` | 空 | 爱发电创作者 user_id；与下面两项都配置齐才启用爱发电收款。可用 `Set-AfdianSecrets.ps1` 加密保存 |
| `AFDIAN_API_TOKEN` | 空 | 爱发电开放接口 API Token（后端查询订单用，不返回前端）。可用 `Set-AfdianSecrets.ps1` 加密保存 |
| `AFDIAN_PLAN_ID` | 空 | 爱发电方案 plan_id（32 位十六进制）。可用 `Set-AfdianSecrets.ps1` 加密保存；想先看账号下有哪些方案就运行 `Get-AfdianPlans.ps1` |
| `STRIPE_SECRET_KEY` | 空 | Stripe 密钥；未配置爱发电时，留空则会员功能进入本地演示模式，不联网也不扣款。可用 `Set-StripeSecrets.ps1` 加密保存 |
| `STRIPE_WEBHOOK_SECRET` | 空 | Stripe 支付通知的签名密钥；留空时由成功页主动向 Stripe 核对订单。可用 `Set-StripeSecrets.ps1` 一并加密保存 |
| `CLIPSAVE_BILLING_PRICE_30D` | `1499` | 30 天会员价格，单位为货币最小单位（分），最低 50 |
| `CLIPSAVE_BILLING_CURRENCY` | `cny` | 收款货币，小写三字母代码 |
| `CLIPSAVE_BILLING_BASE` | 空 | 支付回跳使用的站点地址；留空时用 `http://host:port` |

新增配置：`DEEPSEEK_API_KEY`（仅后端）、`CLIPSAVE_SUMMARY_MODEL`、`CLIPSAVE_SUMMARY_BUDGET`、`CLIPSAVE_SUMMARY_MAX_DURATION`、`CLIPSAVE_ALIGNMENT_PYTHON`、`CLIPSAVE_ALIGNMENT_MODELS`。密钥不进入前端、源码、任务 JSON 或日志。模型与安装资源通过隔离环境加载。

## 测试

```powershell
# 后端
cd backend
..\.venv\Scripts\python.exe -m pytest tests -q

# 前端
cd frontend
npm run typecheck
npm test
npm run build
npm run e2e
```

最新回归（2026-12-07）：后端全量 pytest 通过、1 项隔离对齐环境相关跳过，其中 `test_billing.py` 19 项、`test_auth.py` 14 项通过；前端 44 项单测、类型检查和生产构建通过。字幕/ASR 两条路线在学习页 375px/768px/1024px/1440px 共 28 项、下载工作台 375px/768px/1024px/1440px 共 26 项浏览器检查全部通过，未调用付费 AI。另有并发解析回归（7 轮 × 3 并发、21 次解析全部 succeeded）与离线端到端复跑（复用已付费转录、打桩替代大模型）验证常驻对齐会话与笔记合并链路。账号流程在独立服务上跑通注册→站内信箱验证→退出→重置→新密码登录（375px 无溢出、无脚本报错），并有前端 `node e2e/auth.mjs` 的 mock 回归；会员购买在本地演示模式下跑通注册→登录→下单→演示支付→开通生效→取消回跳（`node e2e/membership.mjs`），Stripe 测试模式已在本机用测试卡完成 Checkout 支付并开通会员，爱发电通道用真实凭据验证到下单链接与 pending 查单（未做真实付款）。2026-12-04 增补公网试用模式：后端新增公网绑定、Host/Origin、每浏览器并发与站内信箱隔离测试；用 `TestClient` 验证 `Host: shipinwu.top` 可注册/登录/退出、`dev-mailbox` 404、跨站 CSRF 403，Edge 实测公网/本地两种账号弹窗行为正确。2026-12-07 增补三层防刷：`test_quota.py` 新增全站每日预算跨任务累计、`day_start` 为本地午夜、以及「未登录提交总结返回 401 `login_required`」三项测试；实测公网 `https://shipinwu.top` 与 `www.shipinwu.top` 首页 200、`/api/ai/status` 返回已配置密钥与 3/3 额度。历史下载与学习工作台验收及当前限制见 [验收报告](docs/验收报告.md)。

可运行 `.\Test-ClipSave.ps1 -BaseUrl http://127.0.0.1:8766`，把测试临时目录和报告定向到 E 盘。学习页 E2E 为 `node frontend/e2e/learning.mjs`，使用明确标注的本地验证会话，不创建假的真实下载记录。

字幕路线页面回归（先构建并启动本机服务）：在 `frontend` 目录运行 `node e2e/subtitles.mjs`。可用 `CLIPSAVE_BASE` 指定服务地址，默认 `http://127.0.0.1:8766`；脚本拦截业务 API，不提交真实总结，截图默认保存至 `E:\Codex产物\视频下载与总结器\字幕优先\outputs`。

常规真实测试仅使用 20–60 秒短片段，优先复用缓存，长视频付费测试须先征得用户同意。WhisperX 在 CPU 上使用 transformers 的重叠分块推理降低内存峰值；失败会保留转录和已完成的对齐，重试复用成功保存的转录。分块时间不是定位精度，句子时间仍由 WhisperX 声学对齐计算。

隔离对齐环境可执行 `python -B -m unittest discover -s tests -p test_alignment_ctc.py`（工作目录 `backend`），离线检查分块边界与时间轴，无需下载模型或调用 API。

## SEO 与推广

- 站内 SEO 已覆盖首页 TDK、Open Graph、JSON-LD、`robots.txt`、`sitemap.xml` 和 8 个静态长尾/事实页（B站 / 抖音 / 小红书 / 快手 / 视频转 MP3 / AI 总结 / 关于 / 常见问题）。
- GEO（生成式引擎优化）已补：6 个长尾页的结论先行摘要、更新时间与 HowTo 结构化数据，`/about/` 与 `/faq/` 事实页，AI 爬虫显式规则，以及 `llms.txt` 的可引用事实。详见 [GEO 优化方案](docs/GEO优化方案.md)。
- 域名与公网部署：P0 硬化已完成，支持「家里电脑 + Cloudflare Tunnel + 便宜域名」的朋友试用形态；正式运营前仍需补出站隔离、真实邮件、按 IP 限流等 P1 项。部署步骤见 [部署与域名方案](docs/部署与域名方案.md)（第 12 节为 Tunnel 实操）。
- 关键词、TDK 管理表、搜索引擎提交步骤见 [SEO 优化方案](docs/SEO优化方案.md)；仓库门面与社区分发见 [GitHub 推广清单](docs/GitHub推广清单.md)。

## 文档

- [SEO 优化方案](docs/SEO优化方案.md)：关键词矩阵、TDK 管理表、上线替换清单、搜索引擎提交与监测。
- [GEO 优化方案](docs/GEO优化方案.md)：结论先行、HowTo / FAQ 结构化数据、AI 爬虫规则、可引用事实与验证清单。
- [部署与域名方案](docs/部署与域名方案.md)：P0 硬化边界、Cloudflare Tunnel 实操、域名/成本、服务器规格、上线顺序与回滚。
- [GitHub 推广清单](docs/GitHub推广清单.md)：仓库 Description / Topics、README 门面、社区分发与 30 天节奏。
- [项目阶段总结](docs/项目阶段总结.md)：本阶段交付、架构、关键修复、最新验证、维护约定与已知限制。
- [字幕优先实现](docs/字幕优先实现.md)：字幕获取与校验、缓存、语音识别回退、费用确认和旧任务兼容。
- [需求分析](docs/需求分析.md)：目标用户、功能/非功能需求编号、范围与排除项、验收标准。
- [方案设计](docs/方案设计.md)：架构、模块职责、数据模型、状态机、API/SSE/IPC 契约、配置、错误码、扩展指引。
- [项目实施方案](docs/项目实施方案.md)：技术选型、可行性、安全与运营边界、阶段计划。
- [验收报告](docs/验收报告.md)：自动化结果、真实平台样本与哈希、人工验收步骤、已知限制。
- [会员与支付接入](docs/会员与Stripe接入.md)：爱发电（国内微信/支付宝）与 Stripe（海外）两条路线的开通、验证与上线指引。

## 免责声明

- 本项目仅用于下载**你拥有版权或已获授权**的公开内容，请遵守目标平台的服务条款与当地法律。
- 不提供 DRM 破解、付费内容绕过、去水印或任何权限规避能力。
- 平台接口与风控随时变化，不保证任何站点长期可用；受阻时会如实报错，不伪造成功。
- 本项目按本机单实例设计；公网试用请使用 `Start-ClipSave-Public.ps1` + Cloudflare Tunnel，并先阅读部署文档的 P0/P1 边界，不要直接把 `127.0.0.1:8765` 暴露到公网。

## 第三方许可

| 组件 | 许可 |
|---|---|
| yt-dlp（零核心修改） | Unlicense |
| FFmpeg / FFprobe | 取决于使用的构建（常见为 GPL），分发须遵守其条款 |
| FastAPI / Pydantic / Uvicorn | MIT / MIT / BSD-3-Clause |
| Playwright（抖音访客浏览器会话） | Apache-2.0 |
| React / Vite / TypeScript | MIT / MIT / Apache-2.0 |

本项目源码采用 [MIT License](LICENSE)。分发打包产物时请一并附上上述依赖的许可证文本；法律结论需专业审核。

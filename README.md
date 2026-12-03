# 视频坞 ClipSave

> 喜欢的视频，一键存到本地。

基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的多平台视频下载 Web 应用：浏览器里粘贴链接，选择画质或音频，下载到自己的电脑。中文界面、任务可取消/重试、刷新不丢历史，**不读取也不使用任何源视频平台的用户登录 Cookie**。视频下载永久免费；学习总结优先复用平台字幕，无可用字幕时使用 DeepSeek 云端转写与 WhisperX 本机对齐，再由 DeepSeek 生成笔记，API 费用由本机配置的账号承担。会员与支付尚未接入。

## 特性

- **单视频工作流**：粘贴链接 → 解析标题/作者/时长/实际可用画质 → 选择档位 → 下载 → 保存。
- **画质与音频**：源站实际提供的多档视频（按高度收敛，最多 6 档）、原始音频（不二次压缩）、MP3 192kbps。
- **任务中心**：排队、下载、后处理、完成、失败、取消；支持取消、重试、删除、刷新恢复。
- **严格成功判定**：进程正常退出 + 成品位于任务目录 + FFprobe 校验通过，才标记成功。
- **安全边界**：域名白名单、服务端生成全部下载参数、会话隔离、Host/Origin 校验、无 shell 拼接。
- **健康检查**：`GET /api/health` 会检查 yt-dlp / FFmpeg / FFprobe / 浏览器引擎 / 数据目录 / 磁盘；界面平时不显示运行状态，只在服务连不上时提示「服务未连接」。
- **本地账号（开发版）**：邮箱 + 密码注册/登录/退出，`scrypt` 加盐哈希、HttpOnly 会话；邮箱验证与找回走站内开发测试信箱，不发送真实邮件。注册或登录时只认领**本浏览器**尚未归属账号的匿名历史，其他账号的历史不动。卡密会员与真实邮件尚未接入，详见 [账号基础设计](docs/账号基础设计.md)。
- **每日免费额度**：免费用户每天可生成 3 次学习总结，平台字幕与云端转写路线都计次；提交时预占、失败或取消自动退还，重试算新的一次。视频下载不限次数、不占额度。额度按身份（匿名浏览器或登录账号）计算，登录认领历史时一并认领当天已用次数。管理员可用 `CLIPSAVE_SUMMARY_FREE_DAILY` 调整或设为 0 关闭限制。
- **会员购买（Stripe）**：一次性买 30 天、不自动续费，开通后学习总结不限次数；视频下载始终免费。付款在 Stripe 托管的收银台完成，本站不接触卡号；未配置 Stripe 密钥时自动进入**本地模拟收银台**，不联网、不扣款也能把全流程走通。接入步骤见 [会员与 Stripe 接入](docs/会员与Stripe接入.md)。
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

Windows 启动（全部新运行数据、模型和临时文件写入 E 盘）：

```powershell
# 仅语音识别回退路线需要：首次准备 CPU 对齐环境及中英文模型，需要数 GB 空间
# 只用平台字幕时可跳过这一步
.\Prepare-Alignment.ps1
# 在本机进程设置 DEEPSEEK_API_KEY，或使用本机已配置的 Windows DPAPI 加密凭证
.\Start-ClipSave.ps1
# 若原服务占用默认端口，可使用 -Port 8766
```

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

## 配置

所有安全参数只从环境变量读取，前端无法提交。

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
| `CLIPSAVE_AUTH_DEVELOPMENT_MODE` | `1` | 本地开发账号模式；仅允许 loopback，公网绑定会被拒绝启动 |
| `CLIPSAVE_SUMMARY_FREE_DAILY` | `3` | 每个身份每天免费生成学习总结的次数；`0` 表示不限次 |
| `STRIPE_SECRET_KEY` | 空 | Stripe 密钥；留空时会员功能进入本地模拟模式，不联网也不扣款 |
| `STRIPE_WEBHOOK_SECRET` | 空 | Stripe 支付通知的签名密钥；留空时由成功页主动向 Stripe 核对订单 |
| `CLIPSAVE_BILLING_PRICE_30D` | `500` | 30 天会员价格，单位为货币最小单位（美分），最低 50 |
| `CLIPSAVE_BILLING_CURRENCY` | `usd` | 收款货币，小写三字母代码 |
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

最新回归（2026-12-03）：后端 196 项通过、1 项隔离对齐环境相关跳过；前端 44 项单测、类型检查和生产构建通过。字幕/ASR 两条路线在学习页 375px/768px/1024px/1440px 共 28 项、下载工作台 375px/768px/1024px/1440px 共 26 项浏览器检查全部通过，未调用付费 AI。另有并发解析回归（7 轮 × 3 并发、21 次解析全部 succeeded）与离线端到端复跑（复用已付费转录、打桩替代大模型）验证常驻对齐会话与笔记合并链路。账号流程在独立服务上跑通注册→测试邮件验证→退出→重置→新密码登录（375px 无溢出、无脚本报错），并有前端 `node e2e/auth.mjs` 的 mock 回归；会员购买在本地模拟模式下跑通注册→登录→下单→模拟支付→开通生效→取消回跳（`node e2e/membership.mjs`），真实 Stripe 沙箱未在本机验证。历史下载与学习工作台验收及当前限制见 [验收报告](docs/验收报告.md)。

可运行 `.\Test-ClipSave.ps1 -BaseUrl http://127.0.0.1:8766`，把测试临时目录和报告定向到 E 盘。学习页 E2E 为 `node frontend/e2e/learning.mjs`，使用明确标注的本地验证会话，不创建假的真实下载记录。

字幕路线页面回归（先构建并启动本机服务）：在 `frontend` 目录运行 `node e2e/subtitles.mjs`。可用 `CLIPSAVE_BASE` 指定服务地址，默认 `http://127.0.0.1:8766`；脚本拦截业务 API，不提交真实总结，截图默认保存至 `E:\Codex产物\视频下载与总结器\字幕优先\outputs`。

常规真实测试仅使用 20–60 秒短片段，优先复用缓存，长视频付费测试须先征得用户同意。WhisperX 在 CPU 上使用 transformers 的重叠分块推理降低内存峰值；失败会保留转录和已完成的对齐，重试复用成功保存的转录。分块时间不是定位精度，句子时间仍由 WhisperX 声学对齐计算。

隔离对齐环境可执行 `python -B -m unittest discover -s tests -p test_alignment_ctc.py`（工作目录 `backend`），离线检查分块边界与时间轴，无需下载模型或调用 API。

## 文档

- [项目阶段总结](docs/项目阶段总结.md)：本阶段交付、架构、关键修复、最新验证、维护约定与已知限制。
- [字幕优先实现](docs/字幕优先实现.md)：字幕获取与校验、缓存、语音识别回退、费用确认和旧任务兼容。
- [需求分析](docs/需求分析.md)：目标用户、功能/非功能需求编号、范围与排除项、验收标准。
- [方案设计](docs/方案设计.md)：架构、模块职责、数据模型、状态机、API/SSE/IPC 契约、配置、错误码、扩展指引。
- [项目实施方案](docs/项目实施方案.md)：技术选型、可行性、安全与运营边界、阶段计划。
- [验收报告](docs/验收报告.md)：自动化结果、真实平台样本与哈希、人工验收步骤、已知限制。
- [会员与 Stripe 接入](docs/会员与Stripe接入.md)：从零注册 Stripe、拿测试密钥、无外网本机测试、切换到正式收款的分步指引。

## 免责声明

- 本项目仅用于下载**你拥有版权或已获授权**的公开内容，请遵守目标平台的服务条款与当地法律。
- 不提供 DRM 破解、付费内容绕过、去水印或任何权限规避能力。
- 平台接口与风控随时变化，不保证任何站点长期可用；受阻时会如实报错，不伪造成功。
- 本项目为本机单实例工具，未实现公网运营所需的 TLS、访问控制与出站隔离，请勿直接暴露到公网。

## 第三方许可

| 组件 | 许可 |
|---|---|
| yt-dlp（零核心修改） | Unlicense |
| FFmpeg / FFprobe | 取决于使用的构建（常见为 GPL），分发须遵守其条款 |
| FastAPI / Pydantic / Uvicorn | MIT / MIT / BSD-3-Clause |
| Playwright（抖音访客浏览器会话） | Apache-2.0 |
| React / Vite / TypeScript | MIT / MIT / Apache-2.0 |

本项目源码采用 [MIT License](LICENSE)。分发打包产物时请一并附上上述依赖的许可证文本；法律结论需专业审核。

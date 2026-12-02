# 视频坞 ClipSave

> 喜欢的视频，一键存到本地。

基于 [yt-dlp](https://github.com/yt-dlp/yt-dlp) 的多平台视频下载 Web 应用：浏览器里粘贴链接，选择画质或音频，下载到自己的电脑。中文界面、任务可取消/重试、刷新不丢历史，**不读取也不使用任何用户登录 Cookie**。视频下载永久免费；AI 视频总结（规划中）对免费用户提供一定额度，超出后可升级专业版。

## 特性

- **单视频工作流**：粘贴链接 → 解析标题/作者/时长/实际可用画质 → 选择档位 → 下载 → 保存。
- **画质与音频**：源站实际提供的多档视频（按高度收敛，最多 6 档）、原始音频（不二次压缩）、MP3 192kbps。
- **任务中心**：排队、下载、后处理、完成、失败、取消；支持取消、重试、删除、刷新恢复。
- **严格成功判定**：进程正常退出 + 成品位于任务目录 + FFprobe 校验通过，才标记成功。
- **安全边界**：域名白名单、服务端生成全部下载参数、会话隔离、Host/Origin 校验、无 shell 拼接。
- **健康检查**：yt-dlp / FFmpeg / FFprobe / 浏览器引擎 / 数据目录 / 磁盘，异常时给中文指引。
- **独特界面**：暖陶土橙 + 琥珀金的消费级媒体工作台，响应式适配 375–1440px。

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
| `CLIPSAVE_DATA_DIR` | `%LOCALAPPDATA%\ClipSave` | 数据库、媒体、工作目录、日志 |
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

当前结果：后端 80 passed、前端单测 22 passed、E2E 26 项 PASS。真实平台下载记录见 [验收报告](docs/验收报告.md)。

## 文档

- [需求分析](docs/需求分析.md)：目标用户、功能/非功能需求编号、范围与排除项、验收标准。
- [方案设计](docs/方案设计.md)：架构、模块职责、数据模型、状态机、API/SSE/IPC 契约、配置、错误码、扩展指引。
- [项目实施方案](docs/项目实施方案.md)：技术选型、可行性、安全与运营边界、阶段计划。
- [验收报告](docs/验收报告.md)：自动化结果、真实平台样本与哈希、人工验收步骤、已知限制。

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

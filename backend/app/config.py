"""服务端可信配置。

所有与安全相关的参数（代理、输出目录、限额）只在本机进程环境中读取，
绝不接受前端提交。
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "ClipSave"
APP_TITLE = "视频坞"


def _default_data_dir() -> Path:
    if os.name == "nt" and Path("E:/Codex产物").is_dir():
        return Path("E:/Codex产物/视频下载与总结器/runtime")
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".clipsave"


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_hosts(name: str) -> tuple[str, ...]:
    """Comma-separated public hostnames, tolerant of pasted URLs.

    `https://shipinwu.top/` -> `shipinwu.top`. Order is preserved and duplicates
    are dropped so the allowlist stays a stable, comparable set.
    """
    seen: dict[str, None] = {}
    for item in (os.environ.get(name) or "").split(","):
        value = item.strip().lower()
        if not value:
            continue
        for prefix in ("https://", "http://"):
            if value.startswith(prefix):
                value = value[len(prefix):]
        value = value.split("/")[0].strip()
        if value:
            seen.setdefault(value, None)
    return tuple(seen)


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8765
    data_dir: Path = field(default_factory=_default_data_dir)
    proxy: str | None = None
    analyze_concurrency: int = 2
    download_concurrency: int = 2
    queue_limit: int = 20
    max_bytes: int = 1024 * 1024 * 1024
    analyze_timeout: float = 60.0
    job_timeout: float = 30 * 60.0
    retention_hours: float = 24.0
    ffmpeg_location: str | None = None
    extra_origins: tuple[str, ...] = ()
    summary_model: str = "deepseek-flash"
    summary_budget: float = 5.0
    summary_max_duration: float = 14400.0
    summary_asr_concurrency: int = 4
    summary_notes_concurrency: int = 3
    # 免费用户每天可生成的学习总结次数；0 表示不限次。
    summary_free_daily: int = 3
    # 全站每天（本地日期）最多花在 DeepSeek 上的钱，跨身份、跨任务累计；
    # 0 表示不做全站封顶。这是给「公开试用」兜底的最后一道闸。
    summary_daily_budget: float = 3.0
    # 公网试用时要求登录后才允许生成学习总结；本机开发保持 False。
    summary_requires_login: bool = False
    # 笔记关联的学习资料最多占多少 GB；超了就从最久没动过的笔记开始释放媒体，
    # 不让访客把服务器磁盘塞满。0 表示不限制。下载成品本身仍按 retention_hours 清理。
    note_media_total_gb: float = 20.0
    alignment_python: str = "E:/Codex产物/视频下载与总结器/alignment-env/Scripts/python.exe"
    alignment_models: str = "E:/Codex产物/模型缓存/视频总结对齐"
    # Explicit local-development mode, never enabled on a public bind.
    auth_development_mode: bool = True
    # Public hostnames allowed by the Host guard (Cloudflare Tunnel / VPS).
    public_hosts: tuple[str, ...] = ()
    # Only trust X-Forwarded-For when the request really came from this proxy.
    trust_proxy_headers: bool = False
    # Free-tier abuse guards: concurrent jobs per anonymous browser.
    anonymous_job_limit: int = 2
    anonymous_analysis_limit: int = 4
    # 会员（Stripe）。密钥只从环境变量读，永不返回前端。
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    billing_price_30d: int = 1499  # 货币最小单位（分），默认 14.99
    billing_currency: str = "cny"
    billing_base: str = ""
    # 爱发电（国内收款）。三项都配置齐才启用，否则回落到 Stripe/本地演示。
    afdian_user_id: str = ""
    afdian_api_token: str = ""
    afdian_plan_id: str = ""

    def validate_auth(self) -> None:
        from urllib.parse import urlsplit

        from .auth import loopback

        if self.auth_development_mode:
            if not loopback(self.host) or any(not loopback(urlsplit(origin).hostname or "") for origin in self.extra_origins):
                raise ValueError("开发账号模式仅允许 loopback host/origins；公网绑定必须设置 CLIPSAVE_AUTH_DEVELOPMENT_MODE=0")
            return
        # Production account mode always needs the public hostnames: even when the
        # bind address is loopback, a Tunnel/proxy forwards the public Host header
        # and the guard would otherwise 403 every request.
        if not self.public_hosts:
            raise ValueError("公网账号模式必须配置 CLIPSAVE_PUBLIC_HOSTS（例如 shipinwu.top,www.shipinwu.top）")

    @classmethod
    def load(cls) -> "Settings":
        data_dir = Path(os.environ.get("CLIPSAVE_DATA_DIR") or _default_data_dir())
        extra = tuple(
            item.strip()
            for item in (os.environ.get("CLIPSAVE_EXTRA_ORIGINS") or "").split(",")
            if item.strip()
        )
        ffmpeg = shutil.which("ffmpeg")
        return cls(
            host=os.environ.get("CLIPSAVE_HOST", "127.0.0.1"),
            port=_env_int("CLIPSAVE_PORT", 8765),
            data_dir=data_dir,
            proxy=os.environ.get("CLIPSAVE_PROXY") or None,
            analyze_concurrency=max(1, _env_int("CLIPSAVE_ANALYZE_CONCURRENCY", 2)),
            download_concurrency=max(1, _env_int("CLIPSAVE_DOWNLOAD_CONCURRENCY", 2)),
            queue_limit=max(1, _env_int("CLIPSAVE_QUEUE_LIMIT", 20)),
            max_bytes=_env_int("CLIPSAVE_MAX_BYTES", 1024 * 1024 * 1024),
            analyze_timeout=_env_float("CLIPSAVE_ANALYZE_TIMEOUT", 60.0),
            job_timeout=_env_float("CLIPSAVE_JOB_TIMEOUT", 30 * 60.0),
            retention_hours=_env_float("CLIPSAVE_RETENTION_HOURS", 24.0),
            ffmpeg_location=str(Path(ffmpeg).parent) if ffmpeg else None,
            extra_origins=extra,
            summary_model=os.environ.get("CLIPSAVE_SUMMARY_MODEL", "deepseek-flash"),
            summary_budget=max(0.01, _env_float("CLIPSAVE_SUMMARY_BUDGET", 5.0)),
            summary_max_duration=_env_float("CLIPSAVE_SUMMARY_MAX_DURATION", 14400.0),
            summary_asr_concurrency=max(1, _env_int("CLIPSAVE_SUMMARY_ASR_CONCURRENCY", 4)),
            summary_notes_concurrency=max(1, _env_int("CLIPSAVE_SUMMARY_NOTES_CONCURRENCY", 3)),
            summary_free_daily=max(0, _env_int("CLIPSAVE_SUMMARY_FREE_DAILY", 3)),
            summary_daily_budget=max(0.0, _env_float("CLIPSAVE_SUMMARY_DAILY_BUDGET", 3.0)),
            summary_requires_login=os.environ.get("CLIPSAVE_SUMMARY_REQUIRES_LOGIN", "0") == "1",
            note_media_total_gb=max(0.0, _env_float("CLIPSAVE_NOTE_MEDIA_TOTAL_GB", 20.0)),
            alignment_python=os.environ.get("CLIPSAVE_ALIGNMENT_PYTHON", cls.alignment_python),
            alignment_models=os.environ.get("CLIPSAVE_ALIGNMENT_MODELS", cls.alignment_models),
            auth_development_mode=os.environ.get("CLIPSAVE_AUTH_DEVELOPMENT_MODE", "1") == "1",
            public_hosts=_env_hosts("CLIPSAVE_PUBLIC_HOSTS"),
            trust_proxy_headers=os.environ.get("CLIPSAVE_TRUST_PROXY_HEADERS", "0") == "1",
            anonymous_job_limit=max(1, _env_int("CLIPSAVE_ANONYMOUS_JOB_LIMIT", 2)),
            anonymous_analysis_limit=max(1, _env_int("CLIPSAVE_ANONYMOUS_ANALYSIS_LIMIT", 4)),
            stripe_secret_key=(os.environ.get("STRIPE_SECRET_KEY") or "").strip(),
            stripe_webhook_secret=(os.environ.get("STRIPE_WEBHOOK_SECRET") or "").strip(),
            billing_price_30d=_env_int("CLIPSAVE_BILLING_PRICE_30D", 1499),
            billing_currency=(os.environ.get("CLIPSAVE_BILLING_CURRENCY") or "cny").strip().lower(),
            billing_base=(os.environ.get("CLIPSAVE_BILLING_BASE") or "").strip(),
            afdian_user_id=(os.environ.get("AFDIAN_USER_ID") or "").strip(),
            afdian_api_token=(os.environ.get("AFDIAN_API_TOKEN") or "").strip(),
            afdian_plan_id=(os.environ.get("AFDIAN_PLAN_ID") or "").strip(),
        )

    # ---- 派生路径 ----
    @property
    def db_path(self) -> Path:
        return self.data_dir / "clipsave.sqlite3"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def work_dir(self) -> Path:
        return self.data_dir / "work"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.media_dir, self.work_dir, self.log_dir):
            path.mkdir(parents=True, exist_ok=True)

    @property
    def allowed_hosts(self) -> set[str]:
        hosts = {f"{self.host}:{self.port}"}
        if self.host in ("127.0.0.1", "0.0.0.0", "::1"):
            hosts.update({f"127.0.0.1:{self.port}", f"localhost:{self.port}"})
        # A public host arrives on the standard port (80/443) and the proxy keeps
        # the original Host header, so no port suffix is appended for these.
        hosts.update(self.public_hosts)
        return hosts

    @property
    def allowed_origins(self) -> set[str]:
        # Public hosts are HTTPS-only; keep plain http for the local addresses.
        origins = {f"http://{host}" for host in self.allowed_hosts if host not in self.public_hosts}
        # Browsers send `Origin: https://<host>` for the TLS site; without this the
        # POST guard rejects every write from the public address.
        origins.update(f"https://{host}" for host in self.public_hosts)
        origins.update(
            {
                "http://127.0.0.1:5173",
                "http://localhost:5173",
            }
        )
        origins.update(self.extra_origins)
        return origins

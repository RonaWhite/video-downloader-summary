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
    alignment_python: str = "E:/Codex产物/视频下载与总结器/alignment-env/Scripts/python.exe"
    alignment_models: str = "E:/Codex产物/模型缓存/视频总结对齐"
    # Explicit local-development mode, never enabled on a public bind.
    auth_development_mode: bool = True
    # 会员（Stripe）。密钥只从环境变量读，永不返回前端。
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    billing_price_30d: int = 500  # 美分，默认 5.00
    billing_currency: str = "usd"
    billing_base: str = ""

    def validate_auth(self) -> None:
        if self.auth_development_mode:
            from .auth import loopback
            from urllib.parse import urlsplit
            if not loopback(self.host) or any(not loopback(urlsplit(origin).hostname or "") for origin in self.extra_origins):
                raise ValueError("开发账号模式仅允许 loopback host/origins；公网绑定必须设置 CLIPSAVE_AUTH_DEVELOPMENT_MODE=0")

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
            alignment_python=os.environ.get("CLIPSAVE_ALIGNMENT_PYTHON", cls.alignment_python),
            alignment_models=os.environ.get("CLIPSAVE_ALIGNMENT_MODELS", cls.alignment_models),
            auth_development_mode=os.environ.get("CLIPSAVE_AUTH_DEVELOPMENT_MODE", "1") == "1",
            stripe_secret_key=(os.environ.get("STRIPE_SECRET_KEY") or "").strip(),
            stripe_webhook_secret=(os.environ.get("STRIPE_WEBHOOK_SECRET") or "").strip(),
            billing_price_30d=_env_int("CLIPSAVE_BILLING_PRICE_30D", 500),
            billing_currency=(os.environ.get("CLIPSAVE_BILLING_CURRENCY") or "usd").strip().lower(),
            billing_base=(os.environ.get("CLIPSAVE_BILLING_BASE") or "").strip(),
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
        return hosts

    @property
    def allowed_origins(self) -> set[str]:
        origins = {f"http://{host}" for host in self.allowed_hosts}
        origins.update(
            {
                "http://127.0.0.1:5173",
                "http://localhost:5173",
            }
        )
        origins.update(self.extra_origins)
        return origins

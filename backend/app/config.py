"""服务端可信配置。

所有与安全相关的参数（代理、输出目录、限额）只在本机进程环境中读取，
绝不接受前端提交。
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "StreamDock"
APP_TITLE = "拾流"


def _default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".streamdock"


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

    @classmethod
    def load(cls) -> "Settings":
        data_dir = Path(os.environ.get("STREAMDOCK_DATA_DIR") or _default_data_dir())
        extra = tuple(
            item.strip()
            for item in (os.environ.get("STREAMDOCK_EXTRA_ORIGINS") or "").split(",")
            if item.strip()
        )
        ffmpeg = shutil.which("ffmpeg")
        return cls(
            host=os.environ.get("STREAMDOCK_HOST", "127.0.0.1"),
            port=_env_int("STREAMDOCK_PORT", 8765),
            data_dir=data_dir,
            proxy=os.environ.get("STREAMDOCK_PROXY") or None,
            analyze_concurrency=max(1, _env_int("STREAMDOCK_ANALYZE_CONCURRENCY", 2)),
            download_concurrency=max(1, _env_int("STREAMDOCK_DOWNLOAD_CONCURRENCY", 2)),
            queue_limit=max(1, _env_int("STREAMDOCK_QUEUE_LIMIT", 20)),
            max_bytes=_env_int("STREAMDOCK_MAX_BYTES", 1024 * 1024 * 1024),
            analyze_timeout=_env_float("STREAMDOCK_ANALYZE_TIMEOUT", 60.0),
            job_timeout=_env_float("STREAMDOCK_JOB_TIMEOUT", 30 * 60.0),
            retention_hours=_env_float("STREAMDOCK_RETENTION_HOURS", 24.0),
            ffmpeg_location=str(Path(ffmpeg).parent) if ffmpeg else None,
            extra_origins=extra,
        )

    # ---- 派生路径 ----
    @property
    def db_path(self) -> Path:
        return self.data_dir / "streamdock.sqlite3"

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

"""Uvicorn 启动入口：`python -m app.main`。"""
from __future__ import annotations

import sys

import uvicorn

from .api import build_app
from .config import Settings


def main() -> int:
    settings = Settings.load()
    app = build_app(settings)
    uvicorn.run(
        app,
        host=settings.host,
        port=settings.port,
        log_level="info",
        access_log=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

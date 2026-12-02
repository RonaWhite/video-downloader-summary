"""API 冒烟测试：会话、健康检查、平台列表、输入校验与文件下载。"""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import SESSION_COOKIE, build_app
from app.config import Settings

BASE = "http://127.0.0.1:8765"


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(data_dir=tmp_path / "data")
    app = build_app(settings)
    with TestClient(app, base_url=BASE) as test_client:
        yield test_client


def test_session_issues_cookie(client: TestClient) -> None:
    response = client.get("/api/session")
    assert response.status_code == 200
    assert response.json() == {"ok": True}
    cookie = client.cookies.get(SESSION_COOKIE)
    assert cookie and len(cookie) == 32
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_health_reports_checks(client: TestClient) -> None:
    payload = client.get("/api/health").json()
    assert payload["status"] in ("ok", "degraded")
    ids = {item["id"] for item in payload["checks"]}
    assert {"yt_dlp", "ffmpeg", "ffprobe", "browser", "data_dir", "disk"} <= ids
    assert payload["limits"]["queue_limit"] == 20
    assert payload["proxy_configured"] is False


def test_platforms_listing(client: TestClient) -> None:
    items = client.get("/api/platforms").json()["items"]
    assert [item["id"] for item in items] == ["bilibili", "douyin", "xiaohongshu", "kuaishou"]
    assert all(item["hosts"] for item in items)


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("https://www.youtube.com/watch?v=abc", "unsupported_platform"),
        ("file:///etc/passwd", "unsupported_scheme"),
        ("https://127.0.0.1/a", "invalid_url"),
    ],
)
def test_analysis_rejects_unsupported_url(client: TestClient, url: str, code: str) -> None:
    response = client.post("/api/analyses", json={"url": url})
    assert response.status_code == 400
    body = response.json()
    assert body["error"]["code"] == code
    assert body["request_id"]


def test_host_guard_blocks_foreign_host(client: TestClient) -> None:
    response = client.get("/api/health", headers={"host": "evil.example.com"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "bad_host"


def test_origin_guard_blocks_foreign_origin(client: TestClient) -> None:
    response = client.get("/api/health", headers={"origin": "https://evil.example.com"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "bad_origin"


def test_artifact_download_sets_utf8_filename(client: TestClient, tmp_path: Path) -> None:
    client.get("/api/session")
    sid = client.cookies.get(SESSION_COOKIE)
    store = client.app.state.store
    media = client.app.state.settings.media_dir
    media.mkdir(parents=True, exist_ok=True)
    target = media / "artifact.bin"
    target.write_bytes(b"clipsave")

    artifact = store.create_artifact(
        job_id="job_test",
        session_id=sid,
        path=str(target),
        filename="测试 视频.mp4",
        mime="video/mp4",
        size=target.stat().st_size,
        sha256="0" * 64,
        duration=1.0,
        probe={},
        expires_at=time.time() + 3600,
    )

    response = client.get(f"/api/artifacts/{artifact['id']}/download")
    assert response.status_code == 200
    assert response.content == b"clipsave"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert "filename*=utf-8''" in disposition
    assert response.headers["cache-control"] == "no-store"


def test_artifact_download_rejects_other_session(client: TestClient, tmp_path: Path) -> None:
    store = client.app.state.store
    media = client.app.state.settings.media_dir
    media.mkdir(parents=True, exist_ok=True)
    target = media / "other.bin"
    target.write_bytes(b"x")
    artifact = store.create_artifact(
        job_id="job_test",
        session_id="deadbeefdeadbeefdeadbeefdeadbeef",
        path=str(target),
        filename="other.mp4",
        mime="video/mp4",
        size=1,
        sha256="0" * 64,
        duration=None,
        probe={},
        expires_at=time.time() + 3600,
    )
    response = client.get(f"/api/artifacts/{artifact['id']}/download")
    assert response.status_code == 404


def test_expired_artifact_returns_410(client: TestClient) -> None:
    client.get("/api/session")
    sid = client.cookies.get(SESSION_COOKIE)
    store = client.app.state.store
    target = client.app.state.settings.media_dir / "gone.bin"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"x")
    artifact = store.create_artifact(
        job_id="job_test",
        session_id=sid,
        path=str(target),
        filename="gone.mp4",
        mime="video/mp4",
        size=1,
        sha256="0" * 64,
        duration=None,
        probe={},
        expires_at=time.time() - 1,
    )
    response = client.get(f"/api/artifacts/{artifact['id']}/download")
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "artifact_expired"
    assert not target.exists()

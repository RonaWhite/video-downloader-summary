"""HTTP API 与同源静态资源入口。"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import time
import uuid
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any

import yt_dlp.version
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import engine, thumbnails
from .auth import Auth, AUTH_COOKIE, MAIL_COOKIE, install_auth_routes
from .billing import Billing, BillingError, install_billing_routes
from .config import Settings
from .dto import RETRYABLE_CODES, analysis_dto, job_dto
from .scheduler import Scheduler, SchedulerError
from .storage import Store
from .summaries import Summaries, install_summary_routes

SESSION_COOKIE = "clipsave_sid"
_SID_RE = re.compile(r"^[0-9a-f]{32}$")
_E_FRONTEND = Path("E:/Codex产物/视频下载与总结器/frontend-dist")
FRONTEND_DIST = Path(os.environ.get("CLIPSAVE_FRONTEND_DIST") or (_E_FRONTEND if os.name == "nt" else Path(__file__).resolve().parents[2] / "frontend" / "dist"))


class AnalysisIn(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class JobIn(BaseModel):
    analysis_id: str = Field(min_length=1, max_length=64)
    option_id: str = Field(min_length=1, max_length=64)


def _error(request: Request, status: int, code: str, message: str, retryable: bool | None = None) -> JSONResponse:
    body = {
        "error": {
            "code": code,
            "message": message,
            "retryable": RETRYABLE_CODES.__contains__(code) if retryable is None else retryable,
        },
        "request_id": getattr(request.state, "request_id", None),
    }
    return JSONResponse(status_code=status, content=body)


@lru_cache(maxsize=4)
def _tool_version(exe: str) -> str | None:
    try:
        proc = subprocess.run(
            [exe, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    return proc.stdout.splitlines()[0][:160]


def _find_browser() -> str | None:
    """返回可用的 Chromium 内核浏览器路径（抖音解析需要访客浏览器会话）。"""
    channel = os.environ.get("CLIPSAVE_BROWSER_CHANNEL")
    candidates: list[str] = []
    if channel:
        candidates.append(channel)
    candidates.extend(
        [
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
    )
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def build_health(settings: Settings) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    ytdlp_version = yt_dlp.version.__version__
    checks.append({"id": "yt_dlp", "label": "yt-dlp", "ok": True, "detail": ytdlp_version})
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    ffmpeg_line = _tool_version(ffmpeg) if ffmpeg else None
    ffprobe_line = _tool_version(ffprobe) if ffprobe else None
    checks.append(
        {
            "id": "ffmpeg",
            "label": "FFmpeg",
            "ok": bool(ffmpeg and ffmpeg_line),
            "detail": ffmpeg_line or "未找到 ffmpeg，合流与音频转换不可用",
        }
    )
    checks.append(
        {
            "id": "ffprobe",
            "label": "FFprobe",
            "ok": bool(ffprobe and ffprobe_line),
            "detail": ffprobe_line or "未找到 ffprobe，无法校验成品",
        }
    )

    browser = _find_browser()
    if importlib.util.find_spec("playwright") is None:
        browser_ok, browser_detail = False, "缺少 playwright，请执行 pip install playwright"
    elif not browser:
        browser_ok, browser_detail = False, "未找到 Chrome/Edge，抖音解析不可用"
    else:
        browser_ok, browser_detail = True, browser
    checks.append(
        {
            "id": "browser",
            "label": "抖音浏览器引擎",
            "ok": browser_ok,
            "detail": browser_detail,
        }
    )

    writable = False
    try:
        settings.ensure_dirs()
        probe = settings.data_dir / f".health-{uuid.uuid4().hex}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        writable = True
    except OSError as exc:
        detail = f"数据目录不可写: {exc}"
    else:
        detail = str(settings.data_dir)
    checks.append({"id": "data_dir", "label": "数据目录", "ok": writable, "detail": detail})

    try:
        usage = shutil.disk_usage(settings.data_dir)
        free = usage.free
    except OSError:
        free = 0
    checks.append(
        {
            "id": "disk",
            "label": "磁盘余量",
            "ok": free >= 512 * 1024 * 1024,
            "detail": f"可用 {free / (1024 ** 3):.1f} GiB",
        }
    )

    return {
        "status": "ok" if all(item["ok"] for item in checks) else "degraded",
        "checks": checks,
        "limits": {
            "max_bytes": settings.max_bytes,
            "queue_limit": settings.queue_limit,
            "download_concurrency": settings.download_concurrency,
            "analyze_concurrency": settings.analyze_concurrency,
            "analyze_timeout": settings.analyze_timeout,
            "job_timeout": settings.job_timeout,
            "retention_hours": settings.retention_hours,
        },
        "proxy_configured": bool(settings.proxy),
        "full_disk_free": free,
    }


def build_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.load()
    settings.validate_auth()
    settings.ensure_dirs()
    store = Store(settings.db_path)
    store.init()
    scheduler = Scheduler(settings, store)
    summaries = Summaries(settings, scheduler)
    auth = Auth(settings, scheduler, summaries)
    billing = Billing(settings, auth)
    billing.init_tables()
    # 会员判定只暴露「这个身份是否在有效期内」，额度与拦截都走这里。
    summaries.member_check = billing.is_member

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        scheduler.start()
        summaries.start()
        try:
            yield
        finally:
            summaries.stop()
            scheduler.stop()

    app = FastAPI(
        title="视频坞 ClipSave",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.store = store
    app.state.scheduler = scheduler
    app.state.summaries = summaries
    app.state.auth = auth
    app.state.billing = billing

    # Account claiming must not race an in-flight anonymous write, but ordinary
    # requests must keep running concurrently: only identity transitions wait.
    identity = {"inflight": 0, "claiming": False}
    identity_cond = asyncio.Condition()

    def claims_identity(path: str, method: str) -> bool:
        return method == "POST" and path in ("/api/auth/register", "/api/auth/login")

    async def enter_identity(path: str, method: str) -> bool:
        """Return True when this request owns the identity transition."""
        async with identity_cond:
            if claims_identity(path, method):
                while identity["inflight"] or identity["claiming"]:
                    await identity_cond.wait()
                identity["claiming"] = True
                return True
            while identity["claiming"]:
                await identity_cond.wait()
            identity["inflight"] += 1
            return False

    async def leave_identity(owner: bool) -> None:
        async with identity_cond:
            if owner:
                identity["claiming"] = False
            else:
                identity["inflight"] -= 1
            identity_cond.notify_all()

    @app.middleware("http")
    async def _guard(request: Request, call_next):  # noqa: ANN001, ANN201
        request.state.request_id = uuid.uuid4().hex[:12]
        # Behind Cloudflare Tunnel every request appears to come from 127.0.0.1.
        # Only honour the forwarded headers when the operator explicitly enabled it,
        # otherwise a client could spoof its own address and dodge rate limits.
        if settings.trust_proxy_headers:
            forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            client_ip = forwarded or request.headers.get("cf-connecting-ip", "").strip()
            if client_ip:
                request.scope["client"] = (client_ip, request.client.port if request.client else 0)
            proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
            if proto in ("http", "https"):
                request.scope["scheme"] = proto
        host = (request.headers.get("host") or "").lower()
        if host not in settings.allowed_hosts:
            return _error(request, 403, "bad_host", "该访问地址不在允许的主机列表中", False)
        origin = request.headers.get("origin")
        if origin and origin not in settings.allowed_origins:
            return _error(request, 403, "bad_origin", "请求来源不受信任", False)

        if request.url.path.startswith("/api/auth/"):
            try:
                auth.check_local(request)
            except SchedulerError as exc:
                return _error(request, exc.status, exc.code, exc.message, False)
            if request.method == "POST" and (
                request.headers.get("sec-fetch-site") == "cross-site"
                or request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json"
            ):
                return _error(request, 403, "auth_csrf_rejected", "账号操作必须使用同源 JSON 请求。", False)

        # Resolve identity, run the route, then release. Account creation/log-in
        # waits for a quiet moment so an anonymous write can never land after the
        # history has been claimed and become orphaned.
        owner = await enter_identity(request.url.path, request.method)
        try:
            sid = request.cookies.get(SESSION_COOKIE) or ""
            # A stale cookie naming an already-claimed identity cannot be reused; the
            # request gets a fresh anonymous id. Account creation must not then mint a
            # second account from a double-submitted form (the first one already claimed).
            stale = bool(sid) and bool(_SID_RE.fullmatch(sid)) and not auth.anonymous_allowed(sid)
            if not _SID_RE.fullmatch(sid) or stale:
                sid = secrets.token_hex(16)
            request.state.cookie_sid = sid
            request.state.identity_stale = stale
            token = request.cookies.get(AUTH_COOKIE, "")
            user = auth.resolve(token)
            request.state.user = user
            request.state.session_id = user["owner_sid"] if user else sid
            request.state.auth_token = token if user else ""
            response = await call_next(request)
        finally:
            await leave_identity(owner)
        response.headers["X-Request-Id"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        # Renew the local identity so saved notes remain reachable in this browser.
        response.set_cookie(
            SESSION_COOKIE, request.state.cookie_sid, httponly=True, samesite="lax",
            max_age=365 * 24 * 3600, path="/",
        )
        if getattr(request.state, "mailbox_cookie", None):
            response.set_cookie(MAIL_COOKIE, request.state.mailbox_cookie, httponly=True, samesite="strict", max_age=86400, path="/")
        if not request.url.path.startswith("/api") and FRONTEND_DIST.exists():
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline';"
                " script-src 'self'; connect-src 'self'; font-src 'self' data:;"
                " frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            )
        if request.url.path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(SchedulerError)
    async def _scheduler_error(request: Request, exc: SchedulerError) -> JSONResponse:
        return _error(request, exc.status, exc.code, exc.message)

    @app.exception_handler(engine.InputError)
    async def _input_error(request: Request, exc: engine.InputError) -> JSONResponse:
        return _error(request, 400, exc.code, exc.message, exc.retryable)

    @app.exception_handler(BillingError)
    async def _billing_error(request: Request, exc: BillingError) -> JSONResponse:
        return _error(request, exc.status, exc.code, exc.message, False)

    @app.exception_handler(HTTPException)
    async def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "http_error"
        message = exc.detail if isinstance(exc.detail, str) else "请求失败"
        return _error(request, exc.status_code, code, message, False)

    @app.get("/api/session")
    def session(request: Request) -> dict[str, Any]:
        return {"ok": True}

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return build_health(settings)

    @app.get("/api/platforms")
    def platforms() -> dict[str, Any]:
        return {
            "items": [
                {
                    "id": key,
                    "label": meta["label"],
                    "hint": meta["hint"],
                    "hosts": list(meta["hosts"]),
                }
                for key, meta in engine.PLATFORMS.items()
            ]
        }

    @app.post("/api/analyses", status_code=202)
    def create_analysis(payload: AnalysisIn, request: Request) -> JSONResponse:
        row = scheduler.submit_analysis(request.state.session_id, payload.url)
        return JSONResponse(status_code=202, content=analysis_dto(row))

    @app.get("/api/analyses/{analysis_id}")
    def get_analysis(analysis_id: str, request: Request) -> JSONResponse:
        row = store.get_analysis(analysis_id, request.state.session_id)
        if not row:
            raise HTTPException(status_code=404, detail="解析结果不存在")
        return JSONResponse(content=analysis_dto(row))

    @app.get("/api/analyses/{analysis_id}/thumbnail")
    def analysis_thumbnail(analysis_id: str, request: Request) -> FileResponse:
        row = store.get_analysis(analysis_id, request.state.session_id)
        if not row:
            raise HTTPException(status_code=404, detail="解析结果不存在")
        raw: dict[str, Any] = {}
        if row.get("meta_json"):
            try:
                loaded = json.loads(row["meta_json"])
                if isinstance(loaded, dict):
                    raw = loaded
            except (TypeError, ValueError):
                raw = {}
        url = raw.get("thumbnail")
        if not isinstance(url, str) or not url:
            raise HTTPException(status_code=404, detail="该视频没有可用封面")
        target = thumbnails.cache_path(settings.media_dir, analysis_id, url)
        try:
            path, mime = thumbnails.fetch(url, target, settings.proxy)
        except thumbnails.ThumbnailError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        return FileResponse(
            path,
            media_type=mime,
            headers={"Cache-Control": "private, max-age=86400"},
        )

    @app.get("/api/jobs")
    def list_jobs(request: Request, limit: int = 50) -> dict[str, Any]:
        limit = max(1, min(limit, 100))
        rows = store.list_jobs(request.state.session_id, limit)
        items = []
        for row in rows:
            artifact = store.get_artifact(row["artifact_id"]) if row.get("artifact_id") else None
            items.append(job_dto(row, artifact))
        return {"items": items}

    @app.post("/api/jobs", status_code=202)
    def create_job(payload: JobIn, request: Request) -> JSONResponse:
        row = scheduler.submit_job(request.state.session_id, payload.analysis_id, payload.option_id)
        return JSONResponse(status_code=202, content=job_dto(row))

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str, request: Request) -> JSONResponse:
        row = store.get_job(job_id, request.state.session_id)
        if not row:
            raise HTTPException(status_code=404, detail="任务不存在")
        artifact = store.get_artifact(row["artifact_id"]) if row.get("artifact_id") else None
        return JSONResponse(content=job_dto(row, artifact))

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, request: Request) -> JSONResponse:
        row = scheduler.cancel_job(request.state.session_id, job_id)
        artifact = store.get_artifact(row["artifact_id"]) if row.get("artifact_id") else None
        return JSONResponse(content=job_dto(row, artifact))

    @app.post("/api/jobs/{job_id}/retry")
    def retry_job(job_id: str, request: Request) -> JSONResponse:
        row = scheduler.retry_job(request.state.session_id, job_id)
        return JSONResponse(content=job_dto(row))

    @app.delete("/api/jobs/{job_id}", status_code=204)
    def delete_job(job_id: str, request: Request) -> JSONResponse:
        scheduler.delete_job(request.state.session_id, job_id)
        return JSONResponse(status_code=204, content=None)

    @app.get("/api/artifacts/{artifact_id}/download", response_model=None)
    def download_artifact(artifact_id: str, request: Request) -> FileResponse | JSONResponse:
        sid = request.state.session_id
        with scheduler._lock:
            artifact = store.get_artifact(artifact_id, sid)
            if not artifact:
                raise HTTPException(status_code=404, detail="文件不存在")
            path = Path(artifact["path"])
            if (artifact["expires_at"] <= time.time() and not artifact.get("retained")) or not path.is_file():
                if not scheduler._active_downloads.get(artifact_id, 0) and not store.artifact_retained(artifact_id):
                    path.unlink(missing_ok=True)
                    store.clear_artifact_reference(artifact_id)
                    store.delete_artifact(artifact_id)
                return _error(request, 410, "artifact_expired", "文件已过期或被清理，请重新下载", True)
            scheduler.begin_download(artifact_id)
        background = BackgroundTask(scheduler.end_download, artifact_id)
        return FileResponse(
            path,
            media_type=artifact.get("mime") or "application/octet-stream",
            filename=artifact["filename"],
            headers={"Cache-Control": "no-store"},
            background=background,
        )

    @app.get("/api/events")
    async def events(request: Request) -> StreamingResponse:
        sid = request.state.session_id

        async def generator():
            q = scheduler.hub.subscribe()
            yield "retry: 3000\n\n"
            try:
                while True:
                    if await request.is_disconnected() or not auth.identity_valid(sid, request.state.auth_token):
                        break
                    try:
                        item = await asyncio.to_thread(q.get, True, 10)
                    except queue.Empty:
                        yield ": ping\n\n"
                        continue
                    if not auth.identity_valid(sid, request.state.auth_token):
                        break
                    if item.get("session_id") != sid:
                        continue
                    payload = json.dumps(item.get("data"), ensure_ascii=False)
                    yield f"event: {item.get('event')}\ndata: {payload}\n\n"
            finally:
                scheduler.hub.unsubscribe(q)

        return StreamingResponse(
            generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
        )

    install_summary_routes(app, summaries)
    install_auth_routes(app, auth)
    install_billing_routes(app, billing)

    if FRONTEND_DIST.exists():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="app")
    else:

        @app.get("/")
        def _no_frontend() -> JSONResponse:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "frontend_missing",
                        "message": "前端尚未构建，请先在 frontend 目录执行 npm run build",
                        "retryable": False,
                    }
                },
            )

    return app

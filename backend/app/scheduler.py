"""单调度器：有界队列、并发、超时、取消、清理与状态恢复。"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import engine
from .config import Settings
from .dto import analysis_dto, job_dto
from .events import EventHub
from .processes import ProcessTree, popen_kwargs
from .storage import Store

BACKEND_DIR = Path(__file__).resolve().parents[1]
CANCEL_GRACE = 6.0
ACTIVE_STATUSES = ("queued", "downloading", "postprocessing", "cancelling")
# 进程退出后，事件文件可能还有最后一行没被读全（写入方刚 flush、或行尾尚未落盘）。
# 收尾时在这段时间内持续补读，避免把「已写好 result 但尾部没读完」误判成 worker_crashed。
SETTLE_SECONDS = 1.0
SETTLE_STEP = 0.05


class SchedulerError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass
class Running:
    kind: str
    task_id: str
    session_id: str
    proc: subprocess.Popen[Any]
    tree: ProcessTree
    work_dir: Path
    event_path: Path
    log_path: Path
    cancel_path: Path
    log_handle: Any
    deadline: float
    offset: int = 0
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    cancelled: bool = False
    timed_out: bool = False
    cancel_requested: float | None = None
    progress: dict[str, Any] = field(default_factory=dict)
    last_db: float = 0.0
    last_publish: float = 0.0


class Scheduler:
    def __init__(self, settings: Settings, store: Store):
        self.settings = settings
        self.store = store
        self.hub = EventHub()
        self._lock = threading.RLock()
        self._running: dict[str, Running] = {}
        self._active_downloads: dict[str, int] = {}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._last_cleanup = 0.0

    # ---------------- 生命周期 ----------------
    def start(self) -> None:
        self.settings.ensure_dirs()
        self.store.mark_interrupted()
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            running = list(self._running.values())
        for item in running:
            item.tree.terminate()
        if self._thread:
            self._thread.join(timeout=8)

    # ---------------- 提交 ----------------
    def submit_analysis(self, session_id: str, raw_url: str) -> dict[str, Any]:
        normalized = engine.normalize_url(raw_url)
        if self.store.count_active_analyses_for(session_id) >= self.settings.anonymous_analysis_limit:
            raise SchedulerError(
                "too_many_analyses",
                f"同一个浏览器同时最多解析 {self.settings.anonymous_analysis_limit} 条链接，请等前面的完成后再试。",
                429,
            )
        if self.store.count_active_analyses() >= 5:
            raise SchedulerError("busy", "解析任务过多，请等待当前解析完成", 429)
        row = self.store.create_analysis(session_id, normalized.url, normalized.platform)
        self._publish("analysis.updated", row["session_id"], analysis_dto(row))
        self._wake.set()
        return row

    def submit_job(self, session_id: str, analysis_id: str, option_id: str) -> dict[str, Any]:
        analysis = self.store.get_analysis(analysis_id, session_id)
        if not analysis:
            raise SchedulerError("not_found", "解析结果不存在或已失效", 404)
        if analysis["status"] != "succeeded":
            raise SchedulerError("analysis_not_ready", "请先完成链接解析", 409)
        try:
            options = json.loads(analysis.get("options_json") or "[]")
        except ValueError:
            options = []
        option = next((item for item in options if item.get("id") == option_id), None)
        if not option:
            raise SchedulerError("invalid_option", "该下载选项不可用，请重新解析", 400)
        if self.store.count_active_jobs_for(session_id) >= self.settings.anonymous_job_limit:
            raise SchedulerError(
                "too_many_jobs",
                f"同一个浏览器同时最多 {self.settings.anonymous_job_limit} 个下载任务，请等前面的完成后再试。",
                429,
            )
        if self.store.count_active_jobs() >= self.settings.queue_limit:
            raise SchedulerError("busy", "队列已满，请稍后再试", 429)
        self._check_disk()
        row = self.store.create_job(session_id, analysis, option)
        self._publish("job.updated", row["session_id"], job_dto(row))
        self._wake.set()
        return row

    def cancel_job(self, session_id: str, job_id: str) -> dict[str, Any]:
        with self._lock:
            return self._cancel_job(session_id, job_id)

    def _cancel_job(self, session_id: str, job_id: str) -> dict[str, Any]:
        job = self.store.get_job(job_id, session_id)
        if not job:
            raise SchedulerError("not_found", "任务不存在", 404)
        status = job["status"]
        if status == "queued":
            self.store.finish_job(job_id, "cancelled")
        elif status in ("downloading", "postprocessing", "cancelling"):
            with self._lock:
                running = self._running.get(job_id)
                if running:
                    if running.cancel_requested is None:
                        running.cancel_requested = time.monotonic()
                        try:
                            running.cancel_path.write_text("cancel", encoding="utf-8")
                        except OSError:
                            pass
                else:
                    self.store.finish_job(job_id, "cancelled")
            if self.store.get_job(job_id, session_id)["status"] not in ("succeeded", "failed", "cancelled"):
                self.store.set_job_status(job_id, "cancelling")
        else:
            raise SchedulerError("invalid_state", "该任务已结束，无法取消", 409)
        updated = self.store.get_job(job_id, session_id)
        assert updated is not None
        self._publish("job.updated", session_id, job_dto(updated, self._artifact_of(updated)))
        return updated

    def retry_job(self, session_id: str, job_id: str) -> dict[str, Any]:
        job = self.store.get_job(job_id, session_id)
        if not job:
            raise SchedulerError("not_found", "任务不存在", 404)
        if job["status"] not in ("failed", "cancelled"):
            raise SchedulerError("invalid_state", "只有失败或已取消的任务可以重试", 409)
        if self.store.count_active_jobs_for(session_id) >= self.settings.anonymous_job_limit:
            raise SchedulerError(
                "too_many_jobs",
                f"同一个浏览器同时最多 {self.settings.anonymous_job_limit} 个下载任务，请等前面的完成后再试。",
                429,
            )
        if self.store.count_active_jobs() >= self.settings.queue_limit:
            raise SchedulerError("busy", "队列已满，请稍后再试", 429)
        self._check_disk()
        self._reset_work_dir(job_id)
        self.store.move_back_to_queue(job_id)
        updated = self.store.get_job(job_id, session_id)
        assert updated is not None
        self._publish("job.updated", session_id, job_dto(updated))
        self._wake.set()
        return updated

    def delete_job(self, session_id: str, job_id: str) -> None:
        job = self.store.get_job(job_id, session_id)
        if not job:
            raise SchedulerError("not_found", "任务不存在", 404)
        with self._lock:
            if job_id in self._running:
                raise SchedulerError("invalid_state", "任务正在运行，请先取消", 409)
        if job["status"] in ("queued", "downloading", "postprocessing"):
            raise SchedulerError("invalid_state", "任务正在队列或运行中，请先取消", 409)
        artifact = self._artifact_of(job)
        if artifact:
            with self._lock:
                if self._active_downloads.get(artifact["id"], 0):
                    raise SchedulerError("source_in_use", "文件正被总结或传输使用，请稍后删除。", 409)
                if self.store.artifact_retained(artifact["id"]):
                    raise SchedulerError("source_in_use", "该文件正作为学习资料保留，请先在相关笔记中移除媒体关联。", 409)
                self._remove_artifact_files(artifact)
                self.store.clear_artifact_reference(artifact["id"])
                self.store.delete_artifact(artifact["id"])
        self.store.delete_job(job_id)
        self._reset_work_dir(job_id)
        self._publish("job.removed", session_id, {"id": job_id})

    # ---------------- 下载占用（清理时避让） ----------------
    def begin_download(self, artifact_id: str) -> None:
        with self._lock:
            self._active_downloads[artifact_id] = self._active_downloads.get(artifact_id, 0) + 1

    def end_download(self, artifact_id: str) -> None:
        with self._lock:
            count = self._active_downloads.get(artifact_id, 0) - 1
            if count <= 0:
                self._active_downloads.pop(artifact_id, None)
            else:
                self._active_downloads[artifact_id] = count

    # ---------------- 主循环 ----------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._poll_running()
                self._enforce_timeouts()
                self._start_pending()
                self._maybe_cleanup()
            except Exception:
                print("[scheduler] " + traceback.format_exc(), file=sys.stderr, flush=True)
            self._wake.wait(0.25)
            self._wake.clear()

    def _start_pending(self) -> None:
        with self._lock:
            running = list(self._running.values())
        analyze_used = sum(1 for item in running if item.kind == "analyze")
        download_used = sum(1 for item in running if item.kind == "download")

        analyze_slots = max(0, self.settings.analyze_concurrency - analyze_used)
        if analyze_slots:
            for row in self.store.queued_analyses(analyze_slots):
                with self._lock:
                    if row["id"] in self._running:
                        continue
                try:
                    self._start_analyze(row)
                except Exception as exc:
                    self.store.finish_analysis_failure(row["id"], "worker_crashed", f"启动解析进程失败: {exc}")
                    self._publish_failure(row)

        download_slots = max(0, self.settings.download_concurrency - download_used)
        if download_slots:
            for row in self.store.queued_jobs(download_slots):
                with self._lock:
                    if row["id"] in self._running:
                        continue
                try:
                    self._check_disk()
                except SchedulerError as exc:
                    self.store.finish_job(row["id"], "failed", error_code=exc.code, error_message=exc.message)
                    self._publish_job(row["id"], row["session_id"])
                    continue
                try:
                    self._start_download(row)
                except Exception as exc:
                    self.store.finish_job(
                        row["id"], "failed", error_code="worker_crashed", error_message=f"启动下载进程失败: {exc}"
                    )
                    self._publish_job(row["id"], row["session_id"])

    def _make_work_dir(self, task_id: str) -> Path:
        work = self.settings.work_dir / task_id
        if work.exists():
            shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True, exist_ok=True)
        return work

    def _reset_work_dir(self, task_id: str) -> None:
        work = self.settings.work_dir / task_id
        shutil.rmtree(work, ignore_errors=True)

    def _spawn(self, request: dict[str, Any], work: Path) -> tuple[subprocess.Popen[Any], ProcessTree, Any]:
        request_path = work / "request.json"
        request_path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        log_path = work / "task.log"
        log_handle = open(log_path, "ab")
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONPATH"] = str(BACKEND_DIR)
        proc = subprocess.Popen(
            [sys.executable, "-m", "app.worker", str(request_path)],
            cwd=str(BACKEND_DIR),
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            env=env,
            **popen_kwargs(),
        )
        tree = ProcessTree()
        tree.attach(proc)
        return proc, tree, log_handle

    def _start_analyze(self, row: dict[str, Any]) -> None:
        analysis_id = row["id"]
        work = self._make_work_dir(analysis_id)
        request = {
            "mode": "analyze",
            "url": row["url"],
            "event_file": str(work / "events.jsonl"),
            "log_file": str(work / "engine.log"),
            "proxy": self.settings.proxy,
            "ffmpeg_location": self.settings.ffmpeg_location,
        }
        proc, tree, handle = self._spawn(request, work)
        running = Running(
            kind="analyze",
            task_id=analysis_id,
            session_id=row["session_id"],
            proc=proc,
            tree=tree,
            work_dir=work,
            event_path=work / "events.jsonl",
            log_path=work / "task.log",
            cancel_path=work / "cancel",
            log_handle=handle,
            deadline=time.time() + self.settings.analyze_timeout,
        )
        with self._lock:
            self._running[analysis_id] = running
        self.store.mark_analysis_running(analysis_id)
        self._publish_analysis(analysis_id, row["session_id"])

    def _start_download(self, row: dict[str, Any]) -> None:
        job_id = row["id"]
        work = self._make_work_dir(job_id)
        try:
            option = json.loads(row["option_json"])
        except ValueError:
            self.store.finish_job(job_id, "failed", error_code="invalid_option", error_message="任务选项损坏，请重新解析")
            self._publish_job(job_id, row["session_id"])
            return
        request = {
            "mode": "download",
            "url": row["url"],
            "work_dir": str(work),
            "option": option,
            "event_file": str(work / "events.jsonl"),
            "log_file": str(work / "engine.log"),
            "cancel_file": str(work / "cancel"),
            "max_bytes": self.settings.max_bytes,
            "proxy": self.settings.proxy,
            "ffmpeg_location": self.settings.ffmpeg_location,
        }
        proc, tree, handle = self._spawn(request, work)
        running = Running(
            kind="download",
            task_id=job_id,
            session_id=row["session_id"],
            proc=proc,
            tree=tree,
            work_dir=work,
            event_path=work / "events.jsonl",
            log_path=work / "task.log",
            cancel_path=work / "cancel",
            log_handle=handle,
            deadline=time.time() + self.settings.job_timeout,
        )
        with self._lock:
            self._running[job_id] = running
        self.store.mark_job_started(job_id)
        self._publish_job(job_id, row["session_id"])

    # ---------------- 事件与收尾 ----------------
    def _poll_running(self) -> None:
        with self._lock:
            items = list(self._running.items())
        for task_id, running in items:
            self._drain(running)
            code = running.proc.poll()
            if code is not None:
                try:
                    running.log_handle.flush()
                    running.log_handle.close()
                except OSError:
                    pass
                self._finalize(running, code)

    def _drain(self, running: Running, final: bool = False) -> int:
        """把事件文件里新增的完整行读进来，返回读到的完整行数。

        ``final=True`` 表示进程已经退出、文件不会再增长：这时文件末尾没有换行的
        半行也可能是完整的 JSON 事件（worker 正常退出时最后一行可能刚好没带换行），
        允许整行解析成功后计入；解析失败仍不推进 offset，等下一次再读。
        """
        try:
            with open(running.event_path, "rb") as handle:
                handle.seek(running.offset)
                chunk = handle.read(262144)
        except FileNotFoundError:
            return 0
        if not chunk:
            return 0
        if not chunk.endswith(b"\n"):
            cut = chunk.rfind(b"\n")
            tail = chunk[cut + 1 :]
            if cut != -1:
                chunk = chunk[: cut + 1]
            else:
                chunk = b""
            if final and tail.strip():
                try:
                    event = json.loads(tail.decode("utf-8", errors="replace"))
                except ValueError:
                    event = None
                if isinstance(event, dict):
                    chunk = chunk + tail
        if not chunk:
            return 0
        handled = 0
        running.offset += len(chunk)
        for line in chunk.decode("utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            self._handle_event(running, event)
            handled += 1
        return handled

    def _settle(self, running: Running) -> None:
        """进程已退出后补读尾部事件，最多等 SETTLE_SECONDS。

        worker 的 EventWriter 逐行 flush，但「进程退出」与「最后一行可见」之间在
        Windows 上不是原子的：文件大小可能还没更新，或最后一行刚好缺换行。这里用
        有上限的重试代替一次性读取，读不到也不阻塞调度线程太久。
        """
        deadline = time.time() + SETTLE_SECONDS
        while True:
            self._drain(running, final=True)
            if running.result is not None or running.error is not None or running.cancelled:
                return
            if time.time() >= deadline:
                return
            time.sleep(SETTLE_STEP)

    def _handle_event(self, running: Running, event: dict[str, Any]) -> None:
        kind = event.get("t")
        now = time.time()
        if kind == "progress":
            running.progress = {
                "phase": "downloading",
                "downloaded_bytes": event.get("downloaded_bytes"),
                "total_bytes": event.get("total_bytes"),
                "speed_bps": event.get("speed"),
                "eta_seconds": event.get("eta"),
                "fragment_index": event.get("fragment_index"),
                "fragment_count": event.get("fragment_count"),
            }
            if running.kind == "download":
                if now - running.last_db >= 0.5:
                    running.last_db = now
                    self.store.update_job_progress(running.task_id, running.progress)
                if now - running.last_publish >= 0.4:
                    running.last_publish = now
                    self._publish_job(running.task_id, running.session_id)
        elif kind == "stage":
            if event.get("phase") == "postprocessing" and event.get("status") == "started":
                running.progress = {
                    **(running.progress or {}),
                    "phase": "postprocessing",
                    "processor": event.get("processor"),
                }
                if running.kind == "download":
                    job = self.store.get_job(running.task_id)
                    if job and job["status"] == "downloading":
                        self.store.set_job_status(running.task_id, "postprocessing")
                    self.store.update_job_progress(running.task_id, running.progress)
                    self._publish_job(running.task_id, running.session_id)
        elif kind == "result":
            running.result = event
        elif kind == "error":
            running.error = event
        elif kind == "cancelled":
            running.cancelled = True

    def _finalize(self, running: Running, exit_code: int) -> None:
        with self._lock:
            self._finish_running(running, exit_code)
            self._running.pop(running.task_id, None)
        shutil.rmtree(running.work_dir, ignore_errors=True)

    def _finish_running(self, running: Running, exit_code: int) -> None:
        if running.timed_out or running.cancelled or running.cancel_requested is not None:
            self._drain(running)
        else:
            self._settle(running)
        running.tree.close()
        try:
            running.log_handle.close()
        except OSError:
            pass

        if running.kind == "analyze":
            self._finalize_analysis(running, exit_code)
        else:
            self._finalize_download(running, exit_code)
        shutil.rmtree(running.work_dir, ignore_errors=True)

    def _finalize_analysis(self, running: Running, exit_code: int) -> None:
        if running.timed_out:
            self.store.finish_analysis_failure(
                running.task_id, "timeout", "解析超时，已终止进程树"
            )
        elif running.result and running.result.get("title"):
            # result 事件是解析的权威输出：只要它完整落盘，退出码非 0 也照样采信
            # （worker 可能在写完结果后、关闭事件文件时才异常退出）。
            data = {
                "title": running.result["title"],
                "uploader": running.result.get("uploader"),
                "duration": running.result.get("duration"),
                "extractor": running.result.get("extractor"),
                "options": running.result.get("options") or [],
                "meta": running.result.get("meta") or {},
            }
            self.store.finish_analysis_success(running.task_id, data)
        elif running.error:
            self.store.finish_analysis_failure(
                running.task_id,
                running.error.get("code", "extract_failed"),
                running.error.get("message", "解析失败"),
            )
        else:
            self.store.finish_analysis_failure(
                running.task_id, "worker_crashed", self._log_tail(running, "解析进程异常退出")
            )
        self._publish_analysis(running.task_id, running.session_id)

    def _finalize_download(self, running: Running, exit_code: int) -> None:
        job = self.store.get_job(running.task_id)
        if not job:
            return

        if running.timed_out:
            self.store.finish_job(
                running.task_id,
                "failed",
                error_code="timeout",
                error_message="任务超时，已终止进程树",
            )
            self._publish_job(running.task_id, running.session_id)
            return

        if running.cancel_requested is not None or running.cancelled or exit_code == 3:
            self.store.finish_job(running.task_id, "cancelled")
            self._publish_job(running.task_id, running.session_id)
            return

        if running.result and exit_code == 0:
            try:
                artifact = self._promote_artifact(job, running)
            except Exception as exc:
                self.store.finish_job(
                    running.task_id,
                    "failed",
                    error_code="salvage_failed",
                    error_message=f"成品落盘或校验失败: {exc}",
                )
            else:
                self.store.finish_job(running.task_id, "succeeded", artifact_id=artifact["id"])
            self._publish_job(running.task_id, running.session_id)
            return

        if running.error:
            self.store.finish_job(
                running.task_id,
                "failed",
                error_code=running.error.get("code", "download_failed"),
                error_message=running.error.get("message", "下载失败"),
            )
        else:
            self.store.finish_job(
                running.task_id, "failed", error_code="worker_crashed", error_message=self._log_tail(running, "下载进程异常退出")
            )
        self._publish_job(running.task_id, running.session_id)

    def _promote_artifact(self, job: dict[str, Any], running: Running) -> dict[str, Any]:
        result = running.result or {}
        source = Path(str(result.get("path", "")))
        root = running.work_dir.resolve()
        resolved = source.resolve()
        resolved.relative_to(root)
        if not resolved.is_file():
            raise RuntimeError("成品文件不存在")
        size = resolved.stat().st_size
        if size <= 0:
            raise RuntimeError("成品文件为空")
        if size > self.settings.max_bytes:
            raise RuntimeError("成品超过单任务大小上限")

        suffix = resolved.suffix.lower()[:10]
        artifact_path = self.settings.media_dir / f"{uuid.uuid4().hex}{suffix}"
        shutil.move(str(resolved), str(artifact_path))
        digest = self._sha256(artifact_path)
        filename = Path(str(result.get("filename") or artifact_path.name)).name
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        expires_at = time.time() + self.settings.retention_hours * 3600
        artifact = self.store.create_artifact(
            job_id=job["id"],
            session_id=job["session_id"],
            path=str(artifact_path),
            filename=filename,
            mime=mime,
            size=size,
            sha256=digest,
            duration=result.get("duration"),
            probe=result.get("probe") or {},
            expires_at=expires_at,
        )
        if result.get("subtitles"):
            try:
                self.store.save_subtitles(artifact, job["url"], result.get("duration") or 0, result["subtitles"])
            except Exception:
                pass  # Optional subtitle persistence must never invalidate downloaded media.
        return artifact

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _log_tail(self, running: Running, fallback: str, limit: int = 400) -> str:
        try:
            data = running.log_path.read_bytes()[-4000:]
            text = data.decode("utf-8", errors="replace").strip()
        except OSError:
            text = ""
        if not text:
            return fallback
        lines = [line for line in text.splitlines() if "error" in line.lower()]
        tail = " ".join(lines[-3:]).strip() or text.splitlines()[-1]
        return (tail[:limit] or fallback)

    def _enforce_timeouts(self) -> None:
        now = time.time()
        mono = time.monotonic()
        with self._lock:
            items = list(self._running.values())
        for running in items:
            if running.cancel_requested and mono - running.cancel_requested > CANCEL_GRACE:
                running.cancelled = True
                running.tree.terminate()
            if now > running.deadline and not running.timed_out:
                running.timed_out = True
                try:
                    running.cancel_path.write_text("timeout", encoding="utf-8")
                except OSError:
                    pass
                running.tree.terminate()

    def _maybe_cleanup(self) -> None:
        now = time.time()
        if now - self._last_cleanup < 60:
            return
        self._last_cleanup = now
        for artifact in self.store.expired_artifacts(now):
            with self._lock:
                busy = self._active_downloads.get(artifact["id"], 0) > 0
                if busy or self.store.artifact_retained(artifact["id"]):
                    continue
                self._remove_artifact_files(artifact)
                self.store.clear_artifact_reference(artifact["id"])
                self.store.delete_artifact(artifact["id"])
            job = self.store.get_job(artifact["job_id"])
            if job:
                self._publish_job(job["id"], job["session_id"])

        cutoff = now - max(self.settings.retention_hours * 3600, 7200)
        try:
            entries = list(self.settings.work_dir.iterdir())
        except OSError:
            return
        with self._lock:
            running_ids = set(self._running)
        for entry in entries:
            if entry.name in running_ids or not entry.is_dir():
                continue
            try:
                if entry.stat().st_mtime < cutoff:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                continue

    def _remove_artifact_files(self, artifact: dict[str, Any]) -> None:
        path = Path(artifact["path"])
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    # ---------------- 工具 ----------------
    def _artifact_of(self, job: dict[str, Any]) -> dict[str, Any] | None:
        artifact_id = job.get("artifact_id")
        if not artifact_id:
            return None
        return self.store.get_artifact(artifact_id)

    def _publish(self, event: str, session_id: str, data: Any) -> None:
        self.hub.publish({"event": event, "session_id": session_id, "data": data})

    def _publish_analysis(self, analysis_id: str, session_id: str) -> None:
        row = self.store.get_analysis(analysis_id)
        if row:
            self._publish("analysis.updated", session_id, analysis_dto(row))

    def _publish_job(self, job_id: str, session_id: str) -> None:
        row = self.store.get_job(job_id)
        if row:
            self._publish("job.updated", session_id, job_dto(row, self._artifact_of(row)))

    def _publish_failure(self, analysis_row: dict[str, Any]) -> None:
        self._publish_analysis(analysis_row["id"], analysis_row["session_id"])

    def _check_disk(self) -> None:
        usage = shutil.disk_usage(self.settings.data_dir)
        if usage.free < 256 * 1024 * 1024:
            raise SchedulerError("disk_full", "磁盘剩余空间不足 256 MiB，无法开始下载", 507)

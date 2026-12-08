"""Summary orchestration and REST endpoints, reusing download process governance."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from .processes import ProcessTree, popen_kwargs
from .quota import QuotaError, charge_in_tx, exhausted_message as quota_message, refund as refund_quota, snapshot as quota_snapshot, day_start as quota_day_start
from .scheduler import SchedulerError
from .summary_store import ACTIVE, SummaryStore, WINDOW_SECONDS
from .summary_types import summary_dto
from .worker import _probe
from .summary_media import MediaPreviews
from .subtitles import ASR_SOURCE, digest, probe_subtitles, public_source


class ArtifactIn(BaseModel):
    artifact_id: str = Field(min_length=1, max_length=64)


class SummaryIn(BaseModel):
    preview_id: str = Field(min_length=1, max_length=64)
    cloud_processing_confirmed: bool


class Summaries:
    def __init__(self, settings, downloads):
        self.settings, self.downloads = settings, downloads
        self.store = SummaryStore(settings.db_path)
        self.store.init()
        self.root = settings.data_dir / "summary_work"
        self.root.mkdir(parents=True, exist_ok=True)
        self.stop_event = threading.Event()
        self.thread = None
        self.running: dict | None = None
        self.leases: dict[str, str] = {}
        self.versions: dict[str, float] = {}
        self.lock = downloads._lock
        self.last_cleanup = 0.0
        self.subtitle_lock = threading.Lock()
        self.media = MediaPreviews(self)
        # Set by the app after billing is wired: returns True when this identity is a member.
        self.member_check = None

    def is_member(self, session: str) -> bool:
        return bool(self.member_check and self.member_check(session))

    def status(self) -> dict:
        models = Path(self.settings.alignment_models)
        ready = (models / "ready.json").is_file() and Path(self.settings.alignment_python).is_file()
        # A stale manifest must not authorize a paid call after weights disappeared.
        ready = ready and all((models/lang/"config.json").is_file() and
            any((models/lang/name).is_file() for name in ("pytorch_model.bin", "model.safetensors")) for lang in ("zh", "en"))
        return {"provider": "DeepSeek", "configured": bool(os.environ.get("DEEPSEEK_API_KEY")),
                "alignment_ready": ready, "model": self.settings.summary_model,
                "max_duration_seconds": self.settings.summary_max_duration, "budget_yuan": self.settings.summary_budget,
                "detail": "优先使用平台字幕；无可用字幕时使用云端转写与本机对齐。" if ready and os.environ.get("DEEPSEEK_API_KEY") else "需要配置 DeepSeek 密钥；仅语音识别路线需要本机对齐模型。"}

    def quota(self, session: str) -> dict:
        """Today's free generations for this identity (Cookie session or account owner)."""
        state = quota_snapshot(self.store._conn(), session, self.settings.summary_free_daily)
        # 会员不限次数：这里只影响展示与拦截，计数仍照常记录，方便日后统计用量。
        if self.member_check is not None and self.member_check(session):
            return {**state, "limited": False, "member": True, "remaining": None}
        return state

    def status_for(self, session: str, signed_in: bool = False) -> dict:
        return {**self.status(), "quota": self.quota(session),
                "requires_login": bool(self.settings.summary_requires_login), "signed_in": bool(signed_in)}

    def start(self):
        self.store.recover()
        self.thread = threading.Thread(target=self.loop, name="summaries", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.media.stop()
        with self.lock:
            if self.running:
                self.running["tree"].terminate()
        if self.thread:
            self.thread.join(10)
        with self.lock:
            if self.running:
                try:
                    self.running["proc"].wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                self.running["tree"].close()
                self.running["handle"].close()
                self.running = None
            for sid in list(self.leases):
                self.release(sid)

    def release(self, sid):
        artifact = self.leases.pop(sid, None)
        if artifact:
            self.downloads.end_download(artifact)

    def get(self, sid, session):
        row = self.store.get(sid, session)
        if not row:
            raise SchedulerError("not_found", "学习笔记不存在。", 404)
        return row

    def dto(self, row):
        dto = summary_dto(row, self.store.usage(row["id"]))
        info = self.media_info(row)
        dto.update(media_available=info["audio_available"], video_available=info["video_available"], media=info)
        return dto

    def media_artifact(self, row):
        if not row.get("media_retained", 1):
            return None
        artifact = self.store.get_artifact(row["artifact_id"], row["session_id"])
        if artifact:
            try:
                Path(artifact["path"]).resolve().relative_to(self.settings.media_dir.resolve())
            except ValueError:
                return None
            if Path(artifact["path"]).is_file():
                return artifact
        return None

    def media_info(self, row):
        artifact = self.media_artifact(row)
        probe = json.loads(artifact.get("probe_json") or "{}") if artifact else {}
        has_video = bool(artifact and probe.get("has_video", artifact.get("mime", "").startswith("video/")))
        preview = self.root / row["id"] / "preview.m4a"
        audio = bool(row.get("media_retained", 1) and (preview.is_file() or artifact))
        candidates = []
        if not has_video and row.get("source_url"):
            for candidate in self.store._conn().execute(
                "SELECT a.* FROM artifacts a JOIN jobs j ON a.job_id=j.id WHERE a.session_id=? AND j.url=? ORDER BY a.created_at DESC LIMIT 30",
                (row["session_id"], row["source_url"])):
                c = dict(candidate)
                cp = json.loads(c.get("probe_json") or "{}")
                if cp.get("has_video") and Path(c["path"]).is_file() and (c["expires_at"] > time.time() or self.store.artifact_retained(c["id"])) and abs((c["duration"] or 0)-row["duration"]) < 2:
                    candidates.append({"artifact_id": c["id"], "filename": c["filename"]})
        return {"retained": bool(row.get("media_retained", 1)), "video_available": has_video,
            "audio_available": audio, "kind": "video" if has_video else "audio" if audio else "missing",
            "codecs": probe.get("codecs", []), "compatibility": self.media.status(artifact) if has_video else {"status": "idle", "percent": 0},
            "candidates": candidates}

    def link_media(self, sid, session, aid):
        with self.lock:
            row = self.get(sid, session)
            if row["status"] in ACTIVE:
                raise SchedulerError("invalid_state", "请等当前总结结束后关联视频。", 409)
            if aid not in {c["artifact_id"] for c in self.media_info(row)["candidates"]}:
                raise SchedulerError("media_invalid", "请选择同一来源、时长一致且仍可用的视频。", 400)
            old = self.media_artifact(row)
            self.store._conn().execute("UPDATE summaries SET artifact_id=?,media_retained=1,updated_at=? WHERE id=?", (aid, time.time(), sid))
            if old:
                self.media.cancel_unused(old)
            return self.dto(self.get(sid, session))

    def unlink_media(self, sid, session):
        with self.lock:
            row = self.get(sid, session)
            if row["status"] in ACTIVE:
                raise SchedulerError("invalid_state", "请等当前总结结束后移除媒体关联。", 409)
            if self.downloads._active_downloads.get("preview:"+sid):
                raise SchedulerError("source_in_use", "音频正在传输，请停止播放后重试。", 409)
            artifact = self.media_artifact(row)
            self.store._conn().execute("UPDATE summaries SET media_retained=0,updated_at=? WHERE id=?", (time.time(), sid))
            (self.root/sid/"preview.m4a").unlink(missing_ok=True)
            if artifact:
                self.media.cancel_unused(artifact)
            return self.dto(self.get(sid, session))

    def _enforce_media_budget(self) -> None:
        """学习资料不能无限占盘：超过全站上限就释放最久没动过的笔记的媒体。

        只翻转 media_retained 标记，真正的文件删除交给 Scheduler 的过期清理，
        这样删除逻辑只有一份；正在播放的笔记跳过。
        """
        limit_gb = self.settings.note_media_total_gb
        if limit_gb <= 0:
            return
        limit = int(limit_gb * 1024 ** 3)
        entries = []
        total = 0
        for row in self.store.retained_media():
            try:
                size = Path(row["path"]).stat().st_size
            except OSError:
                size = 0
            entries.append((float(row["updated_at"] or 0), row, size))
            total += size
        if total <= limit:
            return
        import logging
        released = 0
        for _, row, size in sorted(entries, key=lambda item: item[0]):
            if total <= limit:
                break
            if self.downloads._active_downloads.get("preview:" + row["id"], 0):
                continue
            self.store._conn().execute("UPDATE summaries SET media_retained=0 WHERE id=?", (row["id"],))
            (self.root / row["id"] / "preview.m4a").unlink(missing_ok=True)
            total -= size
            released += 1
        if released:
            logging.getLogger(__name__).warning(
                "学习资料占用超过 %.1f GB 上限，已释放 %d 份最久未使用笔记的媒体", limit_gb, released)

    def source(self, aid, session):
        artifact = self.store.get_artifact(aid, session)
        if not artifact:
            raise SchedulerError("not_found", "下载成品不存在，请先完成下载。", 404)
        path = Path(artifact["path"])
        try:
            path.resolve().relative_to(self.settings.media_dir.resolve())
        except ValueError:
            raise SchedulerError("media_invalid", "成品路径无效。", 400) from None
        if (artifact["expires_at"] <= time.time() and not self.store.artifact_retained(aid)) or not path.is_file():
            raise SchedulerError("source_expired", "成品已过期，请重新下载。", 410)
        if path.stat().st_size > self.settings.max_bytes:
            raise SchedulerError("media_invalid", "成品超过当前文件大小上限。", 400)
        return artifact

    def preview(self, aid, session):
        with self.lock:
            artifact = self.source(aid, session)
            self.downloads.begin_download(aid)
        try:
            probe = _probe(Path(artifact["path"]), self.settings.ffmpeg_location)
            duration = probe.get("duration") or 0
            job = self.store.get_job(artifact["job_id"], session) or {}
            source = dict(ASR_SOURCE)
            if probe.get("has_audio") and 0 < duration <= self.settings.summary_max_duration:
                # Serialize probes outside the download lock, then recheck cache.
                with self.subtitle_lock:
                    source = self.store.cached_subtitles(artifact, job.get("url") or "", duration)
                    if source is None:
                        try:
                            source = probe_subtitles(job.get("url") or "", duration, self.settings.work_dir, self.settings.proxy,
                                json.loads(artifact.get("probe_json") or "{}").get("source_video_id"))
                        except Exception:
                            source = {**ASR_SOURCE, "fallback_reason": "平台字幕暂不可用，将使用语音识别。"}
                        self.store.save_subtitles(artifact, job.get("url") or "", duration, source)
        except Exception:
            raise SchedulerError("media_invalid", "无法读取媒体信息，请检查成品是否可播放及 FFprobe 是否就绪。", 400) from None
        finally:
            self.downloads.end_download(aid)
        duration = probe.get("duration") or 0
        if not probe["has_audio"]:
            raise SchedulerError("no_audio", "该成品没有音轨，无法总结讲解内容。", 400)
        if duration <= 0 or duration > self.settings.summary_max_duration:
            raise SchedulerError("duration_exceeded", "媒体时长无效或超过当前总结时长上限。", 400)
        job = self.store.get_job(artifact["job_id"], session) or {}
        pid = "preview_" + uuid.uuid4().hex
        payload = {"preview_id": pid, "artifact_id": aid, "title": job.get("title") or artifact["filename"],
            "source_url": job.get("url"), "duration": duration, "duration_seconds": duration,
            "model": self.settings.summary_model, "sha256": artifact["sha256"],
            "transcript_source": source, "source_digest": digest(source),
            "requires_alignment": source["kind"] != "subtitle",
            "estimated_asr_yuan": 0 if source["kind"] == "subtitle" else round(duration * .78/3600, 4), "budget_yuan": self.settings.summary_budget,
            "cloud_processing_required": True, "expires_at": time.time()+600}
        self.store._conn().execute("DELETE FROM summary_previews WHERE expires_at<?", (time.time(),))
        self.store._conn().execute("INSERT INTO summary_previews VALUES(?,?,?,?,?)", (pid, session, aid, json.dumps(payload, ensure_ascii=False), time.time()+600))
        return {**payload, "transcript_source": public_source(source)}

    def require_login(self, signed_in: bool) -> None:
        """公网试用期把总结锁在登录之后：匿名只保留下载能力。"""
        if self.settings.summary_requires_login and not signed_in:
            raise SchedulerError("login_required", "学习总结要登录才能用，先登录一下吧。", 401)

    def submit(self, pid, session, confirmed, signed_in=False):
        if not confirmed:
            raise SchedulerError("cloud_confirmation_required", "请确认将音频和转录发送给 DeepSeek。", 400)
        self.require_login(signed_in)
        with self.lock:
            preview = self.store._conn().execute("SELECT * FROM summary_previews WHERE id=? AND session_id=?", (pid, session)).fetchone()
            if not preview or preview["expires_at"] < time.time():
                raise SchedulerError("preview_expired", "确认信息已过期，请重新生成预览。", 410)
            payload = json.loads(preview["payload_json"])
            if payload["model"] != self.settings.summary_model:
                raise SchedulerError("preview_expired", "模型配置已变化，请重新确认。", 409)
            artifact = self.source(preview["artifact_id"], session)
            source = payload.get("transcript_source") or ASR_SOURCE
            if payload.get("sha256") != artifact["sha256"] or payload.get("source_digest", digest(source)) != digest(source):
                raise SchedulerError("preview_expired", "总结输入已变化，请重新确认。", 409)
            fingerprint = hashlib.sha256((artifact["sha256"] + self.settings.summary_model + f"whisperx-3.8.6-window{WINDOW_SECONDS}-zh-en-notes-v1").encode()).hexdigest()
            if source["kind"] == "subtitle":
                fingerprint = digest({"media": artifact["sha256"], "model": self.settings.summary_model,
                                      "source": source, "pipeline": "subtitle-notes-v1"})
            prior = self.store._conn().execute("SELECT * FROM summaries WHERE session_id=? AND fingerprint=?", (session, fingerprint)).fetchone()
            if prior:
                if prior["status"] in {"failed", "cancelled"}:
                    self.store._conn().execute("UPDATE summaries SET artifact_id=?,source_job_id=? WHERE id=?",
                        (artifact["id"], artifact["job_id"], prior["id"]))
                    prior = self.store.get(prior["id"])
                return self.dto(dict(prior)), False
            status = self.status()
            if not status["configured"]:
                raise SchedulerError("ai_not_configured", "尚未配置后端 DeepSeek API key。", 409)
            if source["kind"] != "subtitle" and not status["alignment_ready"]:
                raise SchedulerError("model_not_ready", "本机对齐模型尚未就绪，请先运行准备脚本。", 409)
            required = (0 if source["kind"] == "subtitle" else payload["duration"] * 40000) + 256 * 1024 * 1024
            if shutil.disk_usage(self.settings.data_dir).free < required:
                raise SchedulerError("disk_full", "磁盘空间不足以保存任务音频与检查点，请清理后重试。", 507)
            count = self.store._conn().execute("SELECT COUNT(*) FROM summaries WHERE status NOT IN ('succeeded','failed','cancelled')").fetchone()[0]
            if count >= 10:
                raise SchedulerError("busy", "总结队列已满，请稍后重试。", 429)
            daily = self.quota(session)
            if daily["limited"] and daily["remaining"] <= 0:
                raise SchedulerError("quota_exhausted", quota_message(daily["limit"]), 402)
            # 会员不限次：仍然记录一次用量（便于日后统计），但不设上限。
            quota_limit = 0 if self.is_member(session) else self.settings.summary_free_daily
            # 建行与扣次必须同生同死：额度不够时不能留下一条白跑的任务。
            conn = self.store._conn()
            conn.execute("BEGIN IMMEDIATE")
            try:
                row, fresh = self.store.create(session, artifact, payload, fingerprint, self.settings.summary_model)
                if fresh:
                    # 提交即预占一次；失败或取消由 SummaryStore.finish 退还。
                    charge_in_tx(conn, session, row["id"], quota_limit)
                conn.execute("COMMIT")
            except QuotaError as exc:
                conn.execute("ROLLBACK")
                raise SchedulerError(exc.code, exc.message, exc.status) from None
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            if fresh:
                self.downloads.begin_download(artifact["id"])
                self.leases[row["id"]] = artifact["id"]
            return self.dto(row), fresh

    def action(self, sid, session, action, signed_in=False):
        with self.lock:
            row = self.get(sid, session)
            if action == "cancel":
                if row["status"] == "cancelled":
                    return self.dto(row)
                if row["status"] not in ACTIVE:
                    raise SchedulerError("invalid_state", "任务已结束，无法取消。", 409)
                if self.running and self.running["id"] == sid:
                    self.store._conn().execute("UPDATE summaries SET status='cancelling',updated_at=? WHERE id=?", (time.time(), sid))
                    (self.root / sid / "cancel").write_text("cancel", encoding="utf-8")
                    self.running["cancel_at"] = time.monotonic()
                else:
                    self.store.finish(sid, "cancelled")
                    self.release(sid)
            elif action == "retry":
                if row["status"] not in {"failed", "cancelled"}:
                    raise SchedulerError("invalid_state", "只有失败或取消的任务可重试。", 409)
                self.require_login(signed_in)
                if self.running and self.running["id"] == sid:
                    raise SchedulerError("invalid_state", "正在结束上一次尝试，请稍后重试。", 409)
                status = self.status()
                subtitle_route = json.loads(row.get("transcript_source_json") or "{}").get("kind") == "subtitle"
                if not status["configured"] or (not subtitle_route and not status["alignment_ready"]):
                    raise SchedulerError("model_not_ready", status["detail"], 409)
                count = self.store._conn().execute("SELECT COUNT(*) FROM summaries WHERE status NOT IN ('succeeded','failed','cancelled')").fetchone()[0]
                if count >= 10:
                    raise SchedulerError("busy", "总结队列已满，请稍后重试。", 429)
                # 重试等于重新花钱生成一次，同样要占额度；失败/取消退还过的那次可再用。
                daily = self.quota(session)
                if daily["limited"] and daily["remaining"] <= 0:
                    raise SchedulerError("quota_exhausted", quota_message(daily["limit"]), 402)
                retry_limit = 0 if self.is_member(session) else self.settings.summary_free_daily
                charge_in_tx(self.store._conn(), session, sid, retry_limit)
                windows = self.store.windows(sid)
                if row.get("error_code") == "alignment_incomplete":
                    # Preserve paid ASR checkpoints; only recompute unreliable local alignment.
                    for window in windows:
                        segments = json.loads(window["segments_json"] or "[]")
                        if segments and sum(s.get("alignment") == "aligned" for s in segments) / len(segments) < .95:
                            self.store._conn().execute("UPDATE summary_windows SET segments_json=NULL WHERE summary_id=? AND idx=?", (sid, window["idx"]))
                            (self.root/sid/f"alignment-{window['idx']}.json").unlink(missing_ok=True)
                    windows = self.store.windows(sid)
                complete = len(windows) >= __import__("math").ceil(row["duration"] / WINDOW_SECONDS) and all(w["segments_json"] or not w["text"] for w in windows)
                by_index = {w["idx"]: w for w in windows}
                needs_source = any(not by_index.get(i, {}).get("segments_json") and
                    not (self.root/sid/f"window-{i}.wav").is_file() and
                    (i not in by_index or by_index[i].get("text") != "")
                    for i in range(__import__("math").ceil(row["duration"] / WINDOW_SECONDS)))
                if not subtitle_route and not complete and needs_source:
                    artifact = self.source(row["artifact_id"], session)
                    self.downloads.begin_download(artifact["id"])
                    self.leases[sid] = artifact["id"]
                (self.root / sid / "cancel").unlink(missing_ok=True)
                self.store.attempt(sid)
                self.store._conn().execute("UPDATE summaries SET status='queued',error_code=NULL,error_message=NULL,finished_at=NULL,updated_at=? WHERE id=?", (time.time(), sid))
            elif action == "delete":
                if row["status"] in ACTIVE or self.running and self.running["id"] == sid:
                    raise SchedulerError("invalid_state", "请先取消任务并等待结束。", 409)
                if self.downloads._active_downloads.get("preview:"+sid, 0):
                    raise SchedulerError("source_in_use", "回放正在使用中，请停止回放后删除。", 409)
                media_artifact = self.media_artifact(row)
                conn = self.store._conn()
                conn.execute("BEGIN IMMEDIATE")
                try:
                    for table in ("summary_attempts", "summary_windows", "summary_chunks", "summary_requests"):
                        conn.execute(f"DELETE FROM {table} WHERE summary_id=?", (sid,))
                    conn.execute("DELETE FROM summaries WHERE id=?", (sid,))
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
                shutil.rmtree(self.root/sid, ignore_errors=True)
                if media_artifact:
                    self.media.cancel_unused(media_artifact)
                self.downloads._publish("summary.removed", session, {"id": sid})
                return None
            return self.dto(self.get(sid, session))

    def launch(self, row):
        sid = row["id"]
        root = self.root / sid
        root.mkdir(parents=True, exist_ok=True)
        artifact = self.store.get_artifact(row["artifact_id"], row["session_id"]) or {}
        request = {"id": sid, "db": str(self.settings.db_path), "work": str(root), "source": artifact.get("path", ""),
            "models": self.settings.alignment_models, "alignment_python": self.settings.alignment_python,
            "budget": self.settings.summary_budget, "ffmpeg": shutil.which("ffmpeg") or "ffmpeg",
            "daily_budget": self.settings.summary_daily_budget, "day_start": quota_day_start(),
            "asr_concurrency": self.settings.summary_asr_concurrency,
            "notes_concurrency": self.settings.summary_notes_concurrency}
        path = root / "request.json"
        path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        env = dict(os.environ)
        env.update(PYTHONPATH=str(Path(__file__).resolve().parents[1]), PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", TEMP=str(root), TMP=str(root))
        handle = (root / "worker.log").open("ab")
        try:
            proc = subprocess.Popen([sys.executable, "-B", "-m", "app.summary_worker", str(path)], env=env,
                cwd=Path(__file__).resolve().parents[1], stdout=handle, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, **popen_kwargs())
            tree = ProcessTree()
            tree.attach(proc)
        except BaseException:
            handle.close()
            raise
        self.running = {"id": sid, "proc": proc, "tree": tree, "handle": handle, "started": time.monotonic(), "cancel_at": None}

    def loop(self):
        while not self.stop_event.wait(.5):
            try:
                with self.lock:
                    r = self.running
                    if r:
                        if (r["cancel_at"] and time.monotonic()-r["cancel_at"] > 6) or time.monotonic()-r["started"] > 43200:
                            r["tree"].terminate()
                        if r["proc"].poll() is not None:
                            self.store.finish(r["id"], "failed", code="worker_crashed", message="总结进程意外退出，已保存进度，可重试。")
                            r["tree"].close()
                            r["handle"].close()
                            self.release(r["id"])
                            self.running = None
                    if not self.running:
                        row = self.store._conn().execute("SELECT * FROM summaries WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
                        if row:
                            try:
                                self.launch(dict(row))
                            except Exception:
                                self.store.finish(row["id"], "failed", code="worker_crashed", message="无法启动总结进程。")
                                self.release(row["id"])
                    for row in self.store._conn().execute("SELECT * FROM summaries WHERE updated_at>?", (max(0, time.time()-30),)).fetchall():
                        if self.versions.get(row["id"]) != row["updated_at"]:
                            self.versions[row["id"]] = row["updated_at"]
                            dto = self.dto(dict(row)); dto.pop("result", None)
                            self.downloads._publish("summary.updated", row["session_id"], dto)
                    if time.time()-self.last_cleanup >= 60:
                        self.last_cleanup=time.time()
                        self._enforce_media_budget()
                        for row in self.store._conn().execute("SELECT id FROM summaries WHERE media_retained=0 AND media_expires_at<? AND status IN ('succeeded','failed','cancelled')", (time.time(),)):
                            if not self.downloads._active_downloads.get("preview:"+row["id"], 0):
                                (self.root/row["id"]/"preview.m4a").unlink(missing_ok=True)
                        for row in self.store._conn().execute("SELECT id FROM summaries WHERE finished_at<? AND status IN ('failed','cancelled')", (time.time()-86400,)):
                            for wav in (self.root/row["id"]).glob("window-*.wav"):
                                wav.unlink(missing_ok=True)
            except Exception:
                # Keep the orchestration alive. No cloud responses or credentials in logs.
                import logging
                logging.getLogger(__name__).exception("Summary scheduler iteration failed")


def install_summary_routes(app, service: Summaries):
    router = APIRouter()

    @router.get("/api/ai/status")
    def status(request: Request):
        return service.status_for(request.state.session_id, bool(getattr(request.state, "user", None)))

    @router.post("/api/summary-previews")
    def preview(payload: ArtifactIn, request: Request):
        return service.preview(payload.artifact_id, request.state.session_id)

    @router.post("/api/summaries")
    def create(payload: SummaryIn, request: Request):
        dto, fresh = service.submit(payload.preview_id, request.state.session_id, payload.cloud_processing_confirmed,
                                    bool(getattr(request.state, "user", None)))
        return JSONResponse(dto, status_code=202 if fresh else 200)

    @router.get("/api/summaries")
    def history(request: Request, limit: int = 50, cursor: str | None = None):
        rows = service.store.history(request.state.session_id, max(1, min(limit, 100)), cursor)
        return {"items": [service.dto(r) for r in rows], "next_cursor": rows[-1]["id"] if len(rows) == max(1,min(limit,100)) else None}

    @router.get("/api/summaries/{sid}")
    def detail(sid: str, request: Request):
        return service.dto(service.get(sid, request.state.session_id))

    @router.get("/api/summaries/{sid}/transcript")
    def transcript(sid: str, request: Request, offset: int = 0, limit: int = 100, search: str = "", segment_id: str | None = None, at_seconds: float | None = None):
        service.get(sid, request.state.session_id)
        segments = service.store.segments(sid)
        if search:
            segments = [s for s in segments if search[:500].casefold() in s["text"].casefold()]
        if segment_id:
            offset = next((i for i,s in enumerate(segments) if s["id"] == segment_id), 0)
        elif at_seconds is not None:
            offset = max(0, next((i for i,s in enumerate(segments) if s.get("end_seconds") is not None and s["end_seconds"] >= at_seconds), max(0, len(segments)-limit)) - 5)
        offset, limit = max(0,offset), max(1,min(200,limit))
        return {"items": segments[offset:offset+limit], "total": len(segments), "next_offset": offset+limit if offset+limit < len(segments) else None}

    @router.post("/api/summaries/{sid}/cancel")
    def cancel(sid: str, request: Request):
        return service.action(sid, request.state.session_id, "cancel")

    @router.post("/api/summaries/{sid}/retry")
    def retry(sid: str, request: Request):
        return service.action(sid, request.state.session_id, "retry", bool(getattr(request.state, "user", None)))

    @router.delete("/api/summaries/{sid}", status_code=204)
    def delete(sid: str, request: Request):
        service.action(sid, request.state.session_id, "delete")
        return Response(status_code=204)

    @router.get("/api/summaries/{sid}/media")
    def media(sid: str, request: Request, kind: str = "audio"):
        with service.lock:
            row = service.get(sid, request.state.session_id)
            info = service.media_info(row)
            artifact = service.media_artifact(row)
            if kind in {"video", "compatible"}:
                if not info["video_available"]:
                    raise SchedulerError("media_invalid", "当前关联文件没有可用视频画面。", 410)
                if kind == "compatible":
                    path, mime, lease = service.media.path(artifact), "video/mp4", "compat:"+service.media.key(artifact)
                    if not path.is_file():
                        raise SchedulerError("preview_not_ready", "兼容预览尚未准备好。", 409)
                else:
                    path, mime, lease = Path(artifact["path"]), artifact["mime"], artifact["id"]
            else:
                path, mime, lease = service.root / sid / "preview.m4a", "audio/mp4", "preview:"+sid
                if not info["audio_available"]:
                    raise SchedulerError("source_expired", "回放已过期，笔记和转录仍可阅读、导出。", 410)
                if not path.is_file():
                    path, mime, lease = Path(artifact["path"]), artifact["mime"], artifact["id"]
            service.downloads.begin_download(lease)
        return FileResponse(path, media_type=mime, background=BackgroundTask(service.downloads.end_download, lease), headers={"Cache-Control": "no-store"})

    @router.get("/api/summaries/{sid}/media/status")
    def media_status(sid: str, request: Request):
        return service.media_info(service.get(sid, request.state.session_id))

    @router.post("/api/summaries/{sid}/media/compatible")
    def compatible(sid: str, request: Request, retry: bool = False):
        with service.lock:
            row = service.get(sid, request.state.session_id)
            if not service.media_info(row)["video_available"]:
                raise SchedulerError("media_invalid", "当前关联文件没有可用视频画面。", 410)
            return service.media.start(service.media_artifact(row), retry)

    @router.post("/api/summaries/{sid}/media/link")
    def link(sid: str, payload: ArtifactIn, request: Request):
        return service.link_media(sid, request.state.session_id, payload.artifact_id)

    @router.post("/api/summaries/{sid}/media/compatible/cancel")
    def cancel_compatible(sid: str, request: Request):
        with service.lock:
            row = service.get(sid, request.state.session_id)
            artifact = service.media_artifact(row)
            if not artifact:
                raise SchedulerError("media_invalid", "媒体关联不可用。", 410)
            return service.media.cancel(artifact)

    @router.post("/api/summaries/{sid}/media/unlink")
    def unlink(sid: str, request: Request):
        return service.unlink_media(sid, request.state.session_id)

    @router.get("/api/summaries/{sid}/export")
    def export(sid: str, request: Request, kind: str = "notes", format: str = "md"):
        row = service.get(sid, request.state.session_id)
        segments = service.store.segments(sid)
        if kind == "transcript" and format in {"srt", "vtt"}:
            import pysubs2
            subs = pysubs2.SSAFile()
            for seg in segments:
                if seg["alignment"] == "aligned":
                    subs.append(pysubs2.SSAEvent(start=round(seg["start_seconds"]*1000), end=round(seg["end_seconds"]*1000), text=seg["text"].replace("\n", " ")))
            if not subs:
                raise SchedulerError("alignment_incomplete", "尚无可靠定位，不能导出带时间字幕。", 409)
            text = subs.to_string(format)
            skipped = sum(s["alignment"] != "aligned" for s in segments)
        elif kind == "transcript" and format == "txt":
            text = "\n".join(s["text"] for s in segments) or "\n".join(w["text"] or "" for w in service.store.windows(sid))
            skipped = 0
        elif kind == "notes" and format in {"md", "txt"}:
            if not row["result_json"]:
                raise SchedulerError("summary_not_ready", "学习笔记尚未生成。", 409)
            result = json.loads(row["result_json"])
            def stamp(seconds):
                if seconds is None:
                    return "时间未可靠对齐"
                total = int(seconds)
                return f"{total//3600:02}:{total//60%60:02}:{total%60:02}"
            def evidence(item):
                return "时间："+stamp(item.get("start_seconds"))+" — "+stamp(item.get("end_seconds"))+"；来源句子："+", ".join(item["source_segment_ids"])
            lines = ["# " + row["title"], "", "来源："+(row.get("source_url") or "本机下载成品"), "", result["overview"], "", "## 章节大纲"]
            for chapter in result["chapters"]:
                lines += ["", "### "+chapter["title"], chapter["summary"], evidence(chapter)]
            lines += ["", "## 核心知识"]
            for point in result["knowledge_points"]:
                lines += ["", "### "+point["title"], point["explanation"], evidence(point)]
            source = json.loads(row.get("transcript_source_json") or "null") or ASR_SOURCE
            lines += ["", "## 说明", "文字与定位来源：" + source.get("label", ASR_SOURCE["label"]) + "。请结合原文核对。", *result["limitations"]]
            text, skipped = "\n".join(lines), 0
        else:
            raise SchedulerError("invalid_format", "不支持的导出格式。", 400)
        from urllib.parse import quote
        return Response(text, media_type="text/plain; charset=utf-8", headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["title"][:80]+"."+format, safe=""),
            "X-Unaligned-Segments": str(skipped), "Cache-Control": "no-store"})

    app.include_router(router)

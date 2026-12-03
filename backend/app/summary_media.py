"""Local, bounded FFmpeg previews. Never sends media or credentials to the cloud."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time

from .processes import ProcessTree, popen_kwargs
from .scheduler import SchedulerError
from .worker import _probe


class MediaPreviews:
    def __init__(self, service):
        self.service = service
        self.root = service.settings.data_dir / "learning_previews"
        self.root.mkdir(parents=True, exist_ok=True)
        self.states: dict[str, dict] = {}
        self.threads: list[threading.Thread] = []
        self.slot = threading.Semaphore(1)
        self.stopping = threading.Event()

    def key(self, artifact):
        return hashlib.sha256((artifact["sha256"] + ":h264-aac-720-v1").encode()).hexdigest()

    def path(self, artifact):
        return self.root / (self.key(artifact) + ".mp4")

    def status(self, artifact):
        if self.path(artifact).is_file():
            return {"status": "ready", "percent": 100}
        state = self.states.get(self.key(artifact))
        return {k: v for k, v in (state or {"status": "idle", "percent": 0}).items() if k in {"status", "percent", "message"}}

    def start(self, artifact, retry=False):
        with self.service.lock:
            state = self.status(artifact)
            if state["status"] in {"ready", "queued", "processing", "cancelling"} or state["status"] == "failed" and not retry:
                return state
            if self.stopping.is_set():
                raise SchedulerError("busy", "服务正在关闭，请稍后重试。", 409)
            if sum(s["status"] in {"queued", "processing", "cancelling"} for s in self.states.values()) >= 5:
                raise SchedulerError("busy", "本地视频预览队列已满，请稍后重试。", 429)
            key = self.key(artifact)
            self.states[key] = {"status": "queued", "percent": 0, "cancel": threading.Event()}
            self.service.downloads.begin_download(artifact["id"])
            thread = threading.Thread(target=self._run, args=(artifact, key), name="video-preview", daemon=True)
            self.threads = [t for t in self.threads if t.is_alive()]
            self.threads.append(thread)
            thread.start()
            return self.status(artifact)

    def _run(self, artifact, key):
        state = self.states[key]
        target = self.path(artifact)
        temp = target.with_suffix(".partial.mp4")
        proc = tree = None
        try:
            with self.slot:
                if self.stopping.is_set() or state["cancel"].is_set():
                    raise RuntimeError("cancelled")
                if shutil.disk_usage(self.root).free < max(512*1024**2, artifact["size"] or 0):
                    raise RuntimeError("disk full")
                probe = json.loads(artifact.get("probe_json") or "{}")
                codecs = set(probe.get("codecs", []))
                video_args = ["-c:v", "copy"] if "h264" in codecs and probe.get("video_pixel_format") in {"yuv420p", "yuvj420p"} else [
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-threads", "2",
                    "-vf", "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1", "-pix_fmt", "yuv420p"]
                audio_args = ["-c:a", "copy"] if "aac" in codecs else ["-c:a", "aac", "-b:a", "96k"]
                cmd = [shutil.which("ffmpeg") or "ffmpeg", "-nostdin", "-v", "error", "-y", "-i", artifact["path"],
                    "-map", "0:v:0", "-map", "0:a:0?", *video_args, *audio_args,
                    "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(temp)]
                env = {k: v for k, v in os.environ.items() if k not in {"DEEPSEEK_API_KEY", "CLIPSAVE_SECRET_FILE"}}
                env.update(TEMP=str(self.root), TMP=str(self.root))
                with self.service.lock:
                    state["status"] = "processing"
                    if self.stopping.is_set() or state["cancel"].is_set():
                        raise RuntimeError("cancelled")
                    proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, **popen_kwargs())
                    tree = ProcessTree()
                    tree.attach(proc)
                    state["tree"] = tree
                # Drain progress in a reader thread so cancellation/timeout never waits on readline.
                def progress():
                    for line in proc.stdout:
                        if line.startswith("out_time_us="):
                            try:
                                state["percent"] = min(99, round(int(line.split("=", 1)[1]) / 1e6 / max(artifact["duration"] or 1, 1) * 100))
                            except ValueError:
                                pass
                reader = threading.Thread(target=progress, daemon=True)
                reader.start()
                deadline = time.monotonic() + max(120, (artifact["duration"] or 1) * 4)
                while proc.poll() is None:
                    if self.stopping.wait(.2) or state["cancel"].is_set() or time.monotonic() > deadline:
                        tree.terminate()
                        proc.wait(timeout=10)
                        raise RuntimeError("cancelled or timed out")
                reader.join(5)
                if proc.returncode or not temp.is_file():
                    raise RuntimeError("ffmpeg failed")
                verified = _probe(temp, self.service.settings.ffmpeg_location)
                if not verified.get("has_video") or "h264" not in verified.get("codecs", []) or (probe.get("has_audio") and not verified.get("has_audio")) or abs((verified.get("duration") or 0) - (artifact["duration"] or 0)) > 2:
                    raise RuntimeError("preview verification failed")
                with self.service.lock:
                    if self.stopping.is_set() or state["cancel"].is_set():
                        raise RuntimeError("cancelled")
                    temp.replace(target)
                    state.update(status="ready", percent=100)
        except Exception:
            state.update(status="failed", message="已取消本地兼容处理，可重新准备。" if state["cancel"].is_set() else "本地兼容预览未完成。可重试、播放原文件或使用音频回听；不会调用付费 AI。")
        finally:
            if proc and proc.poll() is None:
                tree.terminate() if tree else proc.terminate()
                proc.wait(timeout=10)
            if tree:
                tree.close()
            if proc and proc.stdout:
                proc.stdout.close()
            state.pop("tree", None)
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass  # A locked partial is never advertised as a playable preview.
            self.service.downloads.end_download(artifact["id"])

    def cancel_unused(self, artifact):
        # Called under the shared lock after unlink/delete; respect every note and stream.
        if self.service.store.artifact_retained(artifact["id"]):
            return
        state = self.states.get(self.key(artifact))
        if state and state["status"] in {"queued", "processing", "cancelling"}:
            state["cancel"].set()
        if not self.service.downloads._active_downloads.get("compat:"+self.key(artifact)):
            try:
                self.path(artifact).unlink(missing_ok=True)
            except OSError:
                pass  # Removing a note must not fail because a rebuildable cache is locked.

    def cancel(self, artifact):
        with self.service.lock:
            state = self.states.get(self.key(artifact))
            if state and state["status"] in {"queued", "processing", "cancelling"}:
                # Cancellation affects the shared preview; keep it explicit in the UI.
                state["cancel"].set()
                state["status"] = "cancelling"
            return self.status(artifact)

    def stop(self):
        self.stopping.set()
        with self.service.lock:
            for state in self.states.values():
                if state.get("tree"):
                    state["tree"].terminate()
        for thread in self.threads:
            thread.join(12)

"""Resident WhisperX alignment session.

The dedicated alignment interpreter is expensive to start: importing
``torch``/``whisperx`` plus loading and quantizing the acoustic model costs
about a minute on a 4-core CPU.  Previously a fresh interpreter was spawned for
every batch of 16 windows, so a one-hour video paid that cost a dozen times.

``AlignmentSession`` keeps one interpreter alive for the whole summary and talks
to it over JSON lines on stdin/stdout.  The parent can therefore

* pay the cold start once, overlapped with cloud transcription, and
* feed windows one by one as soon as their transcript arrives.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from typing import Callable

from .processes import CREATE_NO_WINDOW


class AlignmentError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class AlignmentSession:
    """One resident ``app.alignment_worker --serve`` interpreter."""

    def __init__(self, python: str, models: str, work: Path, *, ctc_chunk_seconds: int = 5,
                 cpu_threads: int = 1, log: Path | None = None):
        self.python = python
        self.models = models
        self.work = work
        self.ctc_chunk_seconds = ctc_chunk_seconds
        self.cpu_threads = cpu_threads
        self.log_path = log or (work / "alignment.log")
        self._proc: subprocess.Popen | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._reader: threading.Thread | None = None
        self._applied_chunk_seconds: int | None = None
        self.started_at: float | None = None
        self.ready_at: float | None = None

    # ---------------- lifecycle ----------------
    def _env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in {"DEEPSEEK_API_KEY", "CLIPSAVE_SECRET_FILE"}}
        env.update(
            HF_HOME=self.models,
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            NLTK_DATA=str(Path(self.models) / "nltk"),
            TORCH_HOME=str(Path(self.models) / "torch"),
            TEMP=str(self.work),
            TMP=str(self.work),
            PYTHONDONTWRITEBYTECODE="1",
            OMP_NUM_THREADS=str(self.cpu_threads),
            MKL_NUM_THREADS=str(self.cpu_threads),
        )
        return env

    def start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self.work.mkdir(parents=True, exist_ok=True)
        self._lines = queue.Queue()
        self._applied_chunk_seconds = None
        self.started_at = time.monotonic()
        self._proc = subprocess.Popen(
            [self.python, "-B", "-m", "app.alignment_worker", "--serve"],
            env=self._env(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(Path(__file__).resolve().parent.parent),
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        self._reader = threading.Thread(target=self._pump, name="alignment-reader", daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        """Move child stdout lines into a queue; a real traceback goes to the log."""
        assert self._proc is not None and self._proc.stdout is not None
        stream = self._proc.stdout
        log = self.log_path.open("ab")
        try:
            for raw in iter(stream.readline, b""):
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                if line.startswith("{") and line.endswith("}"):
                    self._lines.put(line)
                else:
                    log.write(raw if raw.endswith(b"\n") else raw + b"\n")
                    log.flush()
        except (OSError, ValueError):
            pass
        finally:
            log.close()
            self._lines.put(None)

    def stop(self) -> None:
        proc = self._proc
        self._proc = None
        self._applied_chunk_seconds = None
        self.ready_at = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        try:
            # Release the pipe handles so the reader thread can finish.
            if proc.stdout is not None:
                proc.stdout.close()
        except (OSError, ValueError):
            pass
        reader = self._reader
        if reader is not None and reader.is_alive():
            reader.join(5)
        self._reader = None

    def close(self) -> None:
        try:
            if self._proc is not None and self._proc.poll() is None:
                self._send({"cmd": "quit"})
        except (OSError, ValueError, AlignmentError):
            pass
        self.stop()

    # ---------------- protocol ----------------
    def _send(self, message: dict) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            raise AlignmentError("alignment_failed", "对齐进程已退出。")
        try:
            proc.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))
            proc.stdin.flush()
        except (OSError, ValueError):
            raise AlignmentError("alignment_failed", "无法向对齐进程写入数据。") from None

    def _recv(self, timeout: float, check_cancel: Callable[[], None] | None = None) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            if check_cancel is not None:
                check_cancel()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AlignmentError("alignment_failed", "对齐进程长时间无响应。")
            try:
                line = self._lines.get(timeout=min(0.5, remaining))
            except queue.Empty:
                if self._lines.empty() and self._exited():
                    # The child exits right after reporting a fatal error (an
                    # out-of-memory reply, for instance).  Drain what the reader
                    # thread still holds before treating it as a silent crash.
                    line = self._drain_after_exit()
                    if line is None:
                        raise AlignmentError("alignment_failed", "对齐进程异常退出。") from None
                    return json.loads(line)
                continue
            if line is None:
                raise AlignmentError("alignment_failed", "对齐进程异常退出。")
            return json.loads(line)

    def _exited(self) -> bool:
        return self._proc is not None and self._proc.poll() is not None

    def _drain_after_exit(self, wait: float = 2.0) -> str | None:
        """Wait for the reader thread to finish and return the last buffered line."""
        reader = self._reader
        if reader is not None and reader.is_alive():
            reader.join(wait)
        last: str | None = None
        while True:
            try:
                line = self._lines.get_nowait()
            except queue.Empty:
                return last
            if line is None:
                return last
            last = line

    def init(self, *, timeout: float = 300.0) -> None:
        self.start()
        self._send({"cmd": "init", "models": self.models, "cpu_int8": True,
                    "cpu_threads": self.cpu_threads, "chunked_ctc": True,
                    "ctc_chunk_seconds": self.ctc_chunk_seconds})
        reply = self._recv(timeout)
        if not reply.get("ok"):
            raise AlignmentError("alignment_failed", f"对齐进程初始化失败：{reply.get('error')}")
        self._applied_chunk_seconds = self.ctc_chunk_seconds
        self.ready_at = time.monotonic()

    def configure(self, *, ctc_chunk_seconds: int) -> None:
        if self._applied_chunk_seconds == ctc_chunk_seconds:
            return
        self._send({"cmd": "configure", "ctc_chunk_seconds": ctc_chunk_seconds})
        reply = self._recv(300.0)
        if not reply.get("ok"):
            raise AlignmentError("alignment_failed", f"对齐参数调整失败：{reply.get('error')}")
        self._applied_chunk_seconds = ctc_chunk_seconds

    def align(self, item: dict, output: Path, *, timeout: float = 900.0,
              check_cancel: Callable[[], None] | None = None) -> dict:
        self._send({"cmd": "align", "idx": item["idx"], "start": item["start"],
                    "text": item["text"], "audio": item["audio"], "output": str(output)})
        reply = self._recv(timeout, check_cancel)
        if not reply.get("ok"):
            if reply.get("memory"):
                self.stop()
                raise AlignmentError("alignment_memory", reply.get("error") or "对齐内存不足。")
            # One window failing is normally an audio/transcript problem, not a
            # poisoned process; keep the warm session for the remaining windows.
            raise AlignmentError("alignment_window_failed", reply.get("error") or "对齐失败。")
        return {"segments": reply["segments"], "language": reply.get("language"),
                "elapsed_seconds": reply.get("elapsed_seconds")}

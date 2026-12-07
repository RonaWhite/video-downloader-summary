"""Cloud transport and conservative per-request accounting."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import threading
import time

import httpx

from .summary_store import SummaryStore


class SummaryError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class DeepSeek:
    def __init__(self, store: SummaryStore, row: dict, budget: float, cancel: Path,
                 daily_budget: float = 0.0, day_start: float = 0.0):
        self.store, self.row, self.budget, self.cancel = store, row, budget, cancel
        self.daily_budget, self.day_start = daily_budget, day_start
        self.key = os.environ.get("DEEPSEEK_API_KEY", "")
        self._client: httpx.Client | None = None
        self._lock = threading.Lock()
        if not self.key:
            raise SummaryError("ai_not_configured", "请在本机后端配置 DeepSeek API key。")

    def client(self) -> httpx.Client:
        """One pooled client per summary: keep-alive avoids a TLS handshake per call.

        A long video issues dozens of ASR uploads and several chat calls, so the
        saved handshakes add up to seconds without changing the billed tokens.
        """
        with self._lock:
            if self._client is None:
                self._client = httpx.Client(follow_redirects=False, limits=httpx.Limits(
                    max_connections=8, max_keepalive_connections=8))
            return self._client

    def close(self) -> None:
        with self._lock:
            client, self._client = self._client, None
        if client is not None:
            client.close()

    def check_cancel(self) -> None:
        if self.cancel.exists():
            raise SummaryError("cancelled", "任务已取消。")

    def request(self, endpoint: str, kind: str, cost: float, *, seconds: float = 0, payload: dict | None = None, audio: Path | None = None) -> dict:
        for attempt in range(3):
            self.check_cancel()
            rid = self.store.reserve(self.row["id"], self.store.attempt_id(self.row["id"]), kind, cost, self.budget, seconds,
                                     daily_budget=self.daily_budget, day_start=self.day_start)
            if rid is None:
                if self.daily_budget > 0 and self.store.spent_since(self.day_start) + cost > self.daily_budget:
                    raise SummaryError("daily_budget_exceeded",
                        "站点今天的学习总结额度已用完，明天会自动恢复；视频下载仍然免费。")
                raise SummaryError("budget_exceeded", "达到本次总结的费用预留上限；已完成内容已保存，可调整预算后重试。")
            try:
                client = self.client()
                headers = {"Authorization": "Bearer " + self.key}
                if audio:
                    with audio.open("rb") as f:
                        response = client.post("https://api.deepseek.com" + endpoint, headers=headers,
                                               files={"file": ("audio.wav", f, "audio/wav")}, timeout=180)
                else:
                    response = client.post("https://api.deepseek.com" + endpoint, headers=headers,
                                           json=payload, timeout=httpx.Timeout(300, connect=10))
            except httpx.HTTPError:
                # Unknown outcome remains reserved; never claim a timeout was not billed.
                if attempt == 2:
                    raise SummaryError("ai_timeout", "DeepSeek 网络请求超时或连接失败，已保存进度；该请求的计费结果未知。") from None
                self.wait(2 ** attempt)
                continue
            if response.status_code in (401, 403):
                self.store._conn().execute("UPDATE summary_requests SET status='rejected' WHERE id=?", (rid,))
                raise SummaryError("ai_auth_failed", "DeepSeek 拒绝访问，请检查 API key 或接口权限。")
            if response.status_code == 402:
                self.store._conn().execute("UPDATE summary_requests SET status='rejected' WHERE id=?", (rid,))
                raise SummaryError("ai_balance_insufficient", "DeepSeek 余额不足，请在服务商处检查余额。")
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < 2:
                    try:
                        delay = min(30, max(1, float(response.headers.get("Retry-After", 2 ** attempt))))
                    except ValueError:
                        delay = 2 ** attempt
                    self.wait(delay)
                    continue
                raise SummaryError("ai_rate_limited", "DeepSeek 暂时繁忙或限流，请稍后重试。")
            if response.status_code != 200:
                self.store._conn().execute("UPDATE summary_requests SET status='rejected' WHERE id=?", (rid,))
                raise SummaryError("ai_request_failed", f"DeepSeek 接口返回 HTTP {response.status_code}；请检查接口可用性。")
            try:
                data = response.json()
            except (ValueError, TypeError):
                raise SummaryError("ai_response_invalid", "DeepSeek 未返回有效 JSON。") from None
            usage = data.get("usage") or {}
            self.store._conn().execute("UPDATE summary_requests SET status='succeeded',request_id=?,input_tokens=?,output_tokens=? WHERE id=?",
                (str(data.get("request_id") or data.get("id") or "")[:200], usage.get("prompt_tokens"), usage.get("completion_tokens"), rid))
            self.check_cancel()
            return data
        raise AssertionError("unreachable")

    def wait(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.check_cancel()
            time.sleep(.2)

    def transcribe(self, audio: Path, duration: float) -> dict:
        return self.request("/v1/tools/asr", "asr", math.ceil(duration) * .78 / 3600, seconds=math.ceil(duration), audio=audio)

    def complete(self, messages: list[dict]) -> dict:
        # Treat UTF-8 bytes as a deliberately conservative input-token upper bound.
        size = len(json.dumps(messages, ensure_ascii=False).encode("utf-8"))
        cost = size * 9 / 1e6 + 8000 * 27 / 1e6
        response = self.request("/chat/completions", "summary", cost, payload={
            "model": self.row["model"], "messages": messages, "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"}, "max_tokens": 8000, "stream": False})
        try:
            choice = response["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise ValueError()
            content = choice["message"]["content"]
            return json.loads(content)
        except (KeyError, IndexError, ValueError, TypeError):
            raise SummaryError("summary_invalid", "模型响应为空、格式不正确或被截断，请重试。") from None

"""出站请求节流：保护学习通账号与 AI 接口，避免多用户并发触发风控/限流。

本模块提供两层保护：
1. ``RequestThrottle``：按 key（账号/接口地址）限制并发数、请求起始间隔与抖动，
   并支持全局并发上限（多个账号同时访问同一出口时兜底）；
2. ``ThrottledTransport``：httpx 传输层适配器，对安全方法（GET/HEAD）的
   429/5xx 响应做指数退避重试，所有请求都先经过节流槽。
"""
from __future__ import annotations

import asyncio
import random
import time
import weakref
from contextlib import asynccontextmanager
from email.utils import parsedate_to_datetime
from typing import Any, AsyncIterator

import httpx

from app.core.settings import get_settings
from app.utils.logger import logger


class _LoopState:
    def __init__(self, per_key_concurrency: int, global_concurrency: int | None) -> None:
        self.per_key_sems: dict[str, asyncio.Semaphore] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.next_allowed: dict[str, float] = {}
        self.global_sem = (
            asyncio.Semaphore(max(1, global_concurrency)) if global_concurrency else None
        )
        self.per_key_concurrency = max(1, per_key_concurrency)


class RequestThrottle:
    """按 key 键控的异步节流器；状态按事件循环隔离，避免测试/多循环冲突。"""

    def __init__(
        self,
        name: str,
        *,
        per_key_concurrency: int = 2,
        min_interval: float = 0.0,
        jitter: float = 0.0,
        global_concurrency: int | None = None,
    ) -> None:
        self.name = name
        self.per_key_concurrency = max(1, int(per_key_concurrency))
        self.min_interval = max(0.0, float(min_interval))
        self.jitter = max(0.0, float(jitter))
        self.global_concurrency = global_concurrency
        self._states: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopState] = (
            weakref.WeakKeyDictionary()
        )

    def _state(self) -> _LoopState:
        loop = asyncio.get_running_loop()
        state = self._states.get(loop)
        if state is None:
            state = _LoopState(self.per_key_concurrency, self.global_concurrency)
            self._states[loop] = state
        return state

    @asynccontextmanager
    async def slot(self, key: str = "default") -> AsyncIterator[None]:
        state = self._state()
        key = str(key or "default")
        if state.global_sem is not None:
            await state.global_sem.acquire()
        try:
            sem = state.per_key_sems.get(key)
            if sem is None:
                sem = asyncio.Semaphore(state.per_key_concurrency)
                state.per_key_sems[key] = sem
            async with sem:
                if self.min_interval > 0 or self.jitter > 0:
                    lock = state.locks.get(key)
                    if lock is None:
                        lock = asyncio.Lock()
                        state.locks[key] = lock
                    async with lock:
                        wait = state.next_allowed.get(key, 0.0) - time.monotonic()
                        if wait > 0:
                            await asyncio.sleep(wait)
                        if self.jitter > 0:
                            delay = random.uniform(0.0, self.jitter)
                            if delay > 0:
                                await asyncio.sleep(delay)
                        state.next_allowed[key] = time.monotonic() + self.min_interval
                yield
        finally:
            if state.global_sem is not None:
                state.global_sem.release()


def _retry_after_seconds(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(0.0, float(raw.strip()))
    except ValueError:
        try:
            dt = parsedate_to_datetime(raw)
            return max(0.0, dt.timestamp() - time.time())
        except Exception:  # noqa: BLE001
            return None


class ThrottledTransport(httpx.AsyncBaseTransport):
    """基于 httpx 传输层的节流 + GET/HEAD 重试适配器。"""

    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        throttle: RequestThrottle,
        key: str,
        *,
        max_retries: int = 2,
        base_delay: float = 0.8,
        max_delay: float = 12.0,
    ) -> None:
        self.inner = inner
        self.throttle = throttle
        self.key = key or "anonymous"
        self.max_retries = max(0, int(max_retries))
        self.base_delay = max(0.05, float(base_delay))
        self.max_delay = max(self.base_delay, float(max_delay))

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        method = request.method.upper()
        retries = self.max_retries if method in {"GET", "HEAD"} else 0
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                async with self.throttle.slot(self.key):
                    response = await self.inner.handle_async_request(request)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt >= retries:
                    raise
                delay = min(self.max_delay, self.base_delay * (2 ** attempt))
                await asyncio.sleep(delay + random.uniform(0.0, 0.25))
                continue
            if (
                response.status_code not in {429, 500, 502, 503, 504}
                or attempt >= retries
            ):
                return response
            retry_after = _retry_after_seconds(response)
            await response.aclose()
            delay = retry_after if retry_after is not None else min(
                self.max_delay, self.base_delay * (2 ** attempt)
            )
            delay = min(self.max_delay, max(0.0, delay))
            logger.warning(
                "学习通 GET 请求受限/异常（HTTP {}），{:.1f}s 后重试（{}/{}）：{}",
                response.status_code,
                delay,
                attempt + 1,
                retries,
                request.url.path,
            )
            await asyncio.sleep(delay + random.uniform(0.0, 0.2))
        if last_error is not None:  # pragma: no cover - 循环内已 raise
            raise last_error
        raise RuntimeError("学习通请求重试耗尽")  # pragma: no cover

    async def aclose(self) -> None:
        await self.inner.aclose()


settings = get_settings()

# 学习通：单账号低并发 + 请求间隔 + 抖动；多账号共享全局上限（同一服务器出口）
chaoxing_throttle = RequestThrottle(
    "chaoxing",
    per_key_concurrency=settings.chaoxing_max_concurrency,
    min_interval=settings.chaoxing_min_interval_seconds,
    jitter=settings.chaoxing_jitter_seconds,
    global_concurrency=settings.chaoxing_global_max_concurrency,
)

# AI：多个用户共用同一 API Key/提供方时，全局限制并发并平滑请求起始时间
ai_throttle = RequestThrottle(
    "ai",
    per_key_concurrency=settings.ai_max_concurrency,
    min_interval=settings.ai_min_interval_seconds,
    jitter=settings.ai_jitter_seconds,
    global_concurrency=settings.ai_max_concurrency,
)


def ai_request_key(base_url: str) -> str:
    return str(base_url or "default").rstrip("/") or "default"


def retry_delay_seconds(
    attempt: int, base_delay: float, max_delay: float, retry_after: float | None = None
) -> float:
    """AI 429/5xx 重试退避：优先 Retry-After，否则指数退避 + 抖动。"""
    if retry_after is not None:
        return max(0.0, min(max_delay, retry_after))
    exp = min(max_delay, max(0.05, base_delay) * (2 ** max(0, attempt)))
    return min(max_delay, exp + random.uniform(0.0, min(0.6, exp * 0.3)))


def parse_retry_after(response: Any) -> float | None:
    headers = getattr(response, "headers", None)
    if headers is None:
        return None
    raw = headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(0.0, float(str(raw).strip()))
    except ValueError:
        try:
            dt = parsedate_to_datetime(str(raw))
            return max(0.0, dt.timestamp() - time.time())
        except Exception:  # noqa: BLE001
            return None

"""登录二维码预热池：后台提前生成学习通登录二维码，让 /api/auth/qr/create 秒级返回。"""
from __future__ import annotations

import asyncio
import os
import time
from collections import deque

from app.models.schemas import QrLoginResponse
from app.services.session import build_client, session_manager
from app.utils.logger import logger

QR_POOL_SIZE = max(1, int(os.getenv("QR_POOL_SIZE", "3")))
QR_POOL_MAX_AGE = max(20.0, float(os.getenv("QR_POOL_MAX_AGE_SECONDS", "65")))
QR_POOL_WAIT_SECONDS = max(0.2, float(os.getenv("QR_POOL_WAIT_SECONDS", "1.6")))

_pool: deque[tuple[float, QrLoginResponse]] = deque()
_pool_task: asyncio.Task | None = None
_wakeup: asyncio.Event | None = None


async def _close(client) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


async def _generate_entry() -> tuple[float, QrLoginResponse]:
    session_id = session_manager.new_session_id()
    client = build_client(None)
    try:
        result = await client.create_qr(session_id)
    finally:
        await _close(client)
    cookies: list[dict] = []
    if getattr(client, "_client", None) is not None:
        from app.services.chaoxing import export_cookies

        cookies = export_cookies(client._client)  # type: ignore[attr-defined]
    session_manager.save_qr(session_id, result.uuid, result.enc, cookies)
    return time.monotonic(), result


def _prune(now: float | None = None) -> None:
    current = now if now is not None else time.monotonic()
    while _pool and current - _pool[0][0] > QR_POOL_MAX_AGE:
        _pool.popleft()


def _take_pooled() -> tuple[QrLoginResponse, float] | None:
    now = time.monotonic()
    _prune(now)
    if not _pool:
        return None
    created_at, result = _pool.popleft()
    if _wakeup is not None:
        _wakeup.set()
    return result, now - created_at


async def _warm_loop() -> None:
    global _wakeup
    while True:
        _prune()
        if len(_pool) < QR_POOL_SIZE:
            try:
                # 首次预热/突发消费后批量补充，最多并发 2 个生成请求，缩短等待
                batch = min(2, QR_POOL_SIZE - len(_pool))
                results = await asyncio.gather(
                    *(_generate_entry() for _ in range(batch)),
                    return_exceptions=True,
                )
                for item in results:
                    if isinstance(item, BaseException):
                        logger.warning("登录二维码预热失败：{}", item)
                    else:
                        _pool.append(item)
                logger.info("登录二维码预热完成：当前可用 {}", len(_pool))
                if len(_pool) == 0:
                    await asyncio.sleep(2)
                continue
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                logger.warning("登录二维码预热失败，稍后重试：{}", exc)
                await asyncio.sleep(2)
                continue
        if _wakeup is None:
            _wakeup = asyncio.Event()
        _wakeup.clear()
        try:
            await asyncio.wait_for(_wakeup.wait(), timeout=8.0)
        except asyncio.TimeoutError:
            pass


async def start_qr_pool() -> None:
    """在 FastAPI 启动时调用：后台持续预热二维码池。"""
    global _pool_task, _wakeup
    if _pool_task is not None and not _pool_task.done():
        return
    _wakeup = asyncio.Event()
    _pool_task = asyncio.create_task(_warm_loop(), name="autoxxt-qr-pool")
    await asyncio.sleep(0)


async def stop_qr_pool() -> None:
    global _pool_task, _wakeup
    task = _pool_task
    _pool_task = None
    if task is not None and not task.done():
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
    _pool.clear()
    _wakeup = None


async def get_qr_code() -> QrLoginResponse:
    """获取可用二维码：优先使用预热池；冷启动时短暂等待预热或回退即时生成。"""
    pooled = _take_pooled()
    if pooled is not None:
        result, age = pooled
        remaining = max(30, int(float(result.expire_seconds or 120) - age))
        return result.model_copy(update={"expire_seconds": remaining})
    deadline = time.monotonic() + QR_POOL_WAIT_SECONDS
    while time.monotonic() < deadline:
        pooled = _take_pooled()
        if pooled is not None:
            result, age = pooled
            remaining = max(30, int(float(result.expire_seconds or 120) - age))
            return result.model_copy(update={"expire_seconds": remaining})
        await asyncio.sleep(0.04)
    _, result = await _generate_entry()
    if _wakeup is not None:
        _wakeup.set()
    return result

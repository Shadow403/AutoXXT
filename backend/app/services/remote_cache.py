"""学习通远程数据的本地缓存（stale-while-revalidate）。

列表页/详情页的数据来自远端学习通接口，单次请求通常需要 1~4 秒。
这里把最近一次成功结果持久化到本地数据库：

- 首次访问（无缓存）：等待远端请求并写入缓存；
- 缓存命中（30 秒内）：直接返回本地数据；
- 缓存过期：立即返回旧数据，同时在后台刷新，下一次请求即可拿到最新结果；
- 用户手动刷新（force=True）：等待远端刷新，失败时保留旧数据；
- 并发刷新会合并，避免多个相同请求同时打到远端。
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import Any, Awaitable, Callable

from app.core.storage import DatabaseStore
from app.utils.logger import logger

cache_store = DatabaseStore("remote_cache")

FRESH_SECONDS = 30

_inflight: dict[str, asyncio.Task[Any]] = {}


def _cache_key(kind: str, token: str) -> str:
    raw = f"{kind}__{token}"
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in raw)
    return safe[:255]


def load_cache(kind: str, token: str) -> dict[str, Any] | None:
    try:
        entry = cache_store.load(_cache_key(kind, token))
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取远程缓存失败 {}：{}", kind, exc)
        return None
    return entry if isinstance(entry, dict) else None


def save_cache(kind: str, token: str, data: Any) -> None:
    try:
        cache_store.save(
            _cache_key(kind, token),
            {
                "data": data,
                "fetched_at": time.time(),
                "updated_at": datetime.now().isoformat(),
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("写入远程缓存失败 {}：{}", kind, exc)


def _consume_task(task: asyncio.Task[Any]) -> None:
    try:
        task.exception()
    except (asyncio.CancelledError, Exception):  # noqa: BLE001
        pass


async def _save_fetch(key: str, fetcher: Callable[[], Awaitable[Any]]) -> Any:
    data = await fetcher()
    try:
        cache_store.save(
            key,
            {
                "data": data,
                "fetched_at": time.time(),
                "updated_at": datetime.now().isoformat(),
            },
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("写入远程缓存失败 {}：{}", key, exc)
    return data


def _finish_refresh(key: str, task: asyncio.Task[Any]) -> None:
    if _inflight.get(key) is task:
        _inflight.pop(key, None)
    _consume_task(task)


async def _background_refresh(key: str, kind: str, fetcher: Callable[[], Awaitable[Any]]) -> None:
    try:
        await _save_fetch(key, fetcher)
        logger.info("远程缓存后台刷新完成：{}", kind)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("远程缓存后台刷新失败 {}（保留旧数据）：{}", kind, exc)


def _schedule_refresh(key: str, kind: str, fetcher: Callable[[], Awaitable[Any]]) -> None:
    existing = _inflight.get(key)
    if existing is not None and not existing.done():
        return
    try:
        task = asyncio.create_task(_background_refresh(key, kind, fetcher))
    except RuntimeError:
        return
    _inflight[key] = task
    task.add_done_callback(lambda t: _finish_refresh(key, t))


async def get_or_fetch(
    kind: str,
    token: str,
    fetcher: Callable[[], Awaitable[Any]],
    *,
    force: bool = False,
    fresh_seconds: float = FRESH_SECONDS,
) -> Any:
    """返回缓存或在无缓存时等待 fetcher；force 强制等待远端刷新。"""
    key = _cache_key(kind, token)
    try:
        entry = cache_store.load(key)
    except Exception:  # noqa: BLE001
        entry = None
    data = entry.get("data") if isinstance(entry, dict) else None
    has_cache = isinstance(entry, dict) and "data" in entry

    if force or not has_cache:
        existing = _inflight.get(key)
        if existing is not None and not existing.done() and not force:
            # 首次加载的并发请求合并为一个远端请求
            return await existing
        task = asyncio.create_task(_save_fetch(key, fetcher))
        _inflight[key] = task
        task.add_done_callback(lambda t: _finish_refresh(key, t))
        try:
            result = await task
            if force:
                logger.info("远程缓存已强制刷新：{}", kind)
            return result
        except Exception:
            if force and has_cache:
                # 手动刷新失败不要把已有数据清掉，继续使用旧快照
                logger.warning("手动刷新 {} 失败，保留本地缓存", kind)
                return data
            raise

    fetched_at = float(entry.get("fetched_at") or 0)
    age = time.time() - fetched_at
    if age >= fresh_seconds:
        _schedule_refresh(key, kind, fetcher)
    return data

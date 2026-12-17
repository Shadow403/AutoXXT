"""可选的 Redis 缓存层。

数据库始终是主存储；配置 ``REDIS_URL`` 后，读写会经过 Redis 做读穿/写穿缓存，
用于线上多 worker 快速读取会话、任务、报告等文档。Redis 不可用时自动降级为纯数据库，
不影响主流程。
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from app.core.settings import get_settings
from app.utils.logger import logger

_lock = threading.Lock()
_client: Any = None
_client_url = ""
_failure_until = 0.0
_last_error = ""


def _key(store: str, key: str) -> str:
    prefix = (get_settings().redis_prefix or "autoxxt").strip(":")
    return f"{prefix}:{store}:{key}"


def _available() -> bool:
    if not (get_settings().redis_url or "").strip():
        return False
    if time.time() < _failure_until:
        return False
    return True


def _get_client() -> Any:
    global _client, _client_url
    settings = get_settings()
    with _lock:
        if _client is None or _client_url != settings.redis_url:
            import redis

            _client = redis.Redis.from_url(
                settings.redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            _client_url = settings.redis_url
        return _client


def _mark_failure(exc: Exception) -> None:
    global _failure_until, _last_error
    _last_error = str(exc)
    _failure_until = time.time() + 30
    logger.warning("Redis 缓存不可用，已暂时降级为数据库直读：{}", exc)


def cache_get(store: str, key: str) -> dict[str, Any] | None:
    if not _available():
        return None
    try:
        raw = _get_client().get(_key(store, key))
        if raw is None:
            return None
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except Exception as exc:  # noqa: BLE001
        _mark_failure(exc)
        return None


def cache_set(store: str, key: str, data: dict[str, Any]) -> None:
    if not _available():
        return
    try:
        ttl = int(get_settings().redis_cache_ttl or 0)
        kwargs: dict[str, Any] = {}
        if ttl > 0:
            kwargs["ex"] = ttl
        _get_client().set(_key(store, key), json.dumps(data, ensure_ascii=False), **kwargs)
    except Exception as exc:  # noqa: BLE001
        _mark_failure(exc)


def cache_delete(store: str, key: str) -> None:
    if not _available():
        return
    try:
        _get_client().delete(_key(store, key))
    except Exception as exc:  # noqa: BLE001
        _mark_failure(exc)


def cache_status() -> dict[str, Any]:
    settings = get_settings()
    configured = bool((settings.redis_url or "").strip())
    if not configured:
        return {"enabled": False, "connected": False, "url": "", "message": "未配置 REDIS_URL，使用数据库直连"}
    try:
        connected = bool(_get_client().ping())
        info = {
            "enabled": True,
            "connected": connected,
            "url": _mask_url(settings.redis_url),
            "prefix": settings.redis_prefix,
            "ttl": settings.redis_cache_ttl,
        }
        if not connected:
            info["message"] = "Redis 未响应，已降级为数据库直读"
        return info
    except Exception as exc:  # noqa: BLE001
        return {
            "enabled": True,
            "connected": False,
            "url": _mask_url(settings.redis_url),
            "message": f"Redis 连接失败（已降级为数据库直读）：{type(exc).__name__}",
        }


def _mask_url(url: str) -> str:
    try:
        from sqlalchemy.engine.url import make_url

        return make_url(url).render_as_string(hide_password=True)
    except Exception:  # noqa: BLE001
        return "redis://***@***"

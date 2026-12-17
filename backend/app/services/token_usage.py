"""AI Token 用量统计：按学习通 uid 记录每次模型调用的实际 usage，供数据总览/后续计费使用。"""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Iterator

from app.core.storage import normalize_owner_uid, token_usage_store
from app.utils.logger import logger

_usage_uid: ContextVar[str] = ContextVar("autoxxt_usage_uid", default="legacy")
_usage_scene: ContextVar[str] = ContextVar("autoxxt_usage_scene", default="other")
_usage_task: ContextVar[str] = ContextVar("autoxxt_usage_task", default="")
_usage_assignment: ContextVar[str] = ContextVar("autoxxt_usage_assignment", default="")

_SCENES = {"answer", "docx", "submission_files", "persona_prompt", "other"}


def set_usage_context(
    uid: Any,
    *,
    scene: str = "other",
    task_id: str = "",
    assignment_id: str = "",
) -> None:
    """在 AI 后台任务/协程开始时设置用量归属（ContextVar 随当前协程独立）。"""
    _usage_uid.set(normalize_owner_uid(uid))
    _usage_scene.set(scene if scene in _SCENES else "other")
    _usage_task.set(str(task_id or ""))
    _usage_assignment.set(str(assignment_id or ""))


@contextmanager
def usage_scope(
    uid: Any | None = None,
    scene: str = "other",
    *,
    task_id: str | None = None,
    assignment_id: str | None = None,
) -> Iterator[None]:
    """临时切换用途/用户（例如一次 docx 填写调用），退出后恢复外层上下文。"""
    tokens = []
    if uid is not None:
        tokens.append((_usage_uid, _usage_uid.set(normalize_owner_uid(uid))))
    if scene:
        tokens.append((_usage_scene, _usage_scene.set(scene if scene in _SCENES else "other")))
    if task_id is not None:
        tokens.append((_usage_task, _usage_task.set(str(task_id or ""))))
    if assignment_id is not None:
        tokens.append((_usage_assignment, _usage_assignment.set(str(assignment_id or ""))))
    try:
        yield
    finally:
        for var, token in reversed(tokens):
            var.reset(token)


def _to_int(value: Any) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, n)


def estimate_tokens(text: Any) -> int:
    """粗估文本 token（仅当 Provider 未返回 usage 时的兜底）：CJK 1字≈1token，其他可见字符≈3.5字符/token。"""
    value = str(text or "")
    if not value:
        return 0
    cjk = sum(1 for c in value if "\u4e00" <= c <= "\u9fff")
    other = sum(1 for c in value if not c.isspace() and not ("\u4e00" <= c <= "\u9fff"))
    return max(1, round(cjk + other / 3.5))


def _empty_stats() -> dict[str, Any]:
    return {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "calls": 0,
        "estimated_calls": 0,
    }


def _add_stats(bucket: dict[str, Any], event: dict[str, Any]) -> None:
    bucket["prompt_tokens"] += _to_int(event.get("prompt_tokens"))
    bucket["completion_tokens"] += _to_int(event.get("completion_tokens"))
    bucket["total_tokens"] += _to_int(event.get("total_tokens"))
    bucket["calls"] += 1
    if event.get("estimated"):
        bucket["estimated_calls"] += 1


def record_ai_usage(
    usage: dict[str, Any] | None,
    *,
    model: str = "",
    prompt_text: str = "",
    completion_text: str = "",
    scene: str | None = None,
    task_id: str | None = None,
    assignment_id: str | None = None,
) -> dict[str, Any] | None:
    """记录一次 AI 调用的 Token usage 到当前用户（失败不影响业务调用）。"""
    try:
        uid = normalize_owner_uid(_usage_uid.get())
        payload = usage if isinstance(usage, dict) else {}
        prompt_tokens = _to_int(payload.get("prompt_tokens") or payload.get("input_tokens"))
        completion_tokens = _to_int(payload.get("completion_tokens") or payload.get("output_tokens"))
        total_tokens = _to_int(payload.get("total_tokens"))
        estimated = False
        if not total_tokens and not prompt_tokens and not completion_tokens:
            # Provider 未返回 usage：按字符估算并在汇总中标记 estimated_calls
            prompt_tokens = estimate_tokens(prompt_text) if prompt_text else 0
            completion_tokens = estimate_tokens(completion_text) if completion_text else 0
            total_tokens = prompt_tokens + completion_tokens
            estimated = True
        if not total_tokens:
            total_tokens = prompt_tokens + completion_tokens
        if total_tokens <= 0:
            return None
        now = datetime.now().astimezone()
        prompt_details = payload.get("prompt_tokens_details") if isinstance(payload.get("prompt_tokens_details"), dict) else {}
        completion_details = payload.get("completion_tokens_details") if isinstance(payload.get("completion_tokens_details"), dict) else {}
        event = {
            "event_id": uuid.uuid4().hex,
            "uid": uid,
            "created_at": now.isoformat(),
            "date": now.strftime("%Y-%m-%d"),
            "model": str(model or ""),
            "scene": scene or _usage_scene.get() or "other",
            "task_id": str(task_id if task_id is not None else _usage_task.get()),
            "assignment_id": str(assignment_id if assignment_id is not None else _usage_assignment.get()),
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "estimated": estimated,
            "cached_tokens": _to_int(payload.get("prompt_cache_hit_tokens") or prompt_details.get("cached_tokens")),
            "reasoning_tokens": _to_int(completion_details.get("reasoning_tokens")),
        }
        token_usage_store.for_user(uid).save(event["event_id"], event)
        return event
    except Exception as exc:  # noqa: BLE001
        logger.warning("记录 AI Token 用量失败（不影响调用）：{}", exc)
        return None


def summarize_token_usage(uid: Any) -> dict[str, Any]:
    """汇总当前学习通账号的累计/今日/按用途/按模型/按日 Token 用量。"""
    owner = normalize_owner_uid(uid)
    scoped = token_usage_store.for_user(owner)
    total = _empty_stats()
    today = _empty_stats()
    by_scene: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}
    by_day: dict[str, dict[str, Any]] = {}
    today_str = datetime.now().astimezone().strftime("%Y-%m-%d")
    tracking_since = ""
    try:
        for key in scoped.keys():
            event = scoped.load(key)
            if not isinstance(event, dict):
                continue
            _add_stats(total, event)
            day = str(event.get("date") or str(event.get("created_at") or "")[:10])
            if day == today_str:
                _add_stats(today, event)
            scene = str(event.get("scene") or "other")
            _add_stats(by_scene.setdefault(scene, _empty_stats()), event)
            model = str(event.get("model") or "unknown")
            _add_stats(by_model.setdefault(model, _empty_stats()), event)
            if day:
                _add_stats(by_day.setdefault(day, _empty_stats()), event)
                if not tracking_since or day < tracking_since:
                    tracking_since = day
    except Exception as exc:  # noqa: BLE001
        logger.warning("汇总 AI Token 用量失败：{}", exc)
    return {
        "total": total,
        "today": today,
        "by_scene": by_scene,
        "by_model": by_model,
        "daily": [
            {"date": day, **stats}
            for day, stats in sorted(by_day.items(), reverse=True)
        ],
        "tracking_since": tracking_since,
        "updated_at": datetime.now().astimezone().isoformat(),
    }

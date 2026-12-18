"""提交与设置接口：手动提交、自动提交开关。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_confirmed
from app.core.settings import get_settings
from app.core.storage import assignments_store, config_store, normalize_owner_uid, storage_status, tasks_store
from app.core.version import get_version
from app.models.schemas import (
    Assignment,
    Question,
    SettingsInfo,
    SettingsUpdate,
    TaskInfo,
    TaskStatus,
)
from app.services.ai_worker import _do_submit
from app.services.session import session_manager
from app.services.text_normalize import normalize_data

router = APIRouter()
settings_router = APIRouter()


def _uid(token: str) -> str:
    return normalize_owner_uid(session_manager.user_uid(token) or token)


@router.post("/{task_id}", response_model=TaskInfo)
async def submit_task(
    task_id: str,
    token: str = Depends(require_confirmed),
) -> TaskInfo:
    uid = _uid(token)
    scoped_tasks = tasks_store.for_user(uid)
    scoped_assignments = assignments_store.for_user(uid)
    data = scoped_tasks.load(task_id)
    if not data:
        raise HTTPException(status_code=404, detail="任务不存在")
    assignment_data = scoped_assignments.load(data["assignment_id"])
    if not assignment_data:
        raise HTTPException(status_code=404, detail="作业不存在")
    assignment = Assignment(**normalize_data(assignment_data))
    questions = [Question(**q) for q in data.get("answers", [])]
    from app.api.assignments import _task_to_info

    data["status"] = TaskStatus.SUBMITTING.value
    data["updated_at"] = datetime.now().isoformat()
    scoped_tasks.save(task_id, data)

    result = await _do_submit(
        token,
        assignment,
        questions,
        submission_files=data.get("submission_files", []),
    )
    if result.get("ok"):
        data["status"] = TaskStatus.SUBMITTED.value
        data["error"] = None
        from app.api.assignments import _mark_assignment_submitted

        _mark_assignment_submitted(scoped_assignments, data["assignment_id"])
    else:
        data["status"] = TaskStatus.DONE.value
        data["error"] = result.get("message", "提交失败，请重试")
    data["updated_at"] = datetime.now().isoformat()
    scoped_tasks.save(task_id, data)
    return _task_to_info(data)


def _load_auto_submit(uid: str = "legacy") -> bool:
    cfg = config_store.for_user(uid).load("global")
    if cfg is not None and "auto_submit" in cfg:
        return bool(cfg["auto_submit"])
    return get_settings().auto_submit_default


@settings_router.get("", response_model=SettingsInfo)
async def get_settings_info(token: str = Depends(require_confirmed)) -> SettingsInfo:
    s = get_settings()
    uid = _uid(token)
    return SettingsInfo(
        auto_submit=_load_auto_submit(uid),
        ai_provider=s.ai_provider,
        ai_model=s.ai_model,
        version=get_version(),
    )


@settings_router.put("", response_model=SettingsInfo)
async def update_settings(
    body: SettingsUpdate,
    token: str = Depends(require_confirmed),
) -> SettingsInfo:
    uid = _uid(token)
    scoped_config = config_store.for_user(uid)
    cfg = scoped_config.load("global") or {}
    cfg["auto_submit"] = body.auto_submit
    scoped_config.save("global", cfg)
    return await get_settings_info(token)


@settings_router.get("/storage")
async def get_storage_info(token: str = Depends(require_confirmed)) -> dict[str, Any]:
    """查看当前数据库后端、Redis 缓存与各实体记录数（隐藏密码）。"""
    return storage_status(_uid(token))

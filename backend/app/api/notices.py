"""收件箱通知接口：通知列表、发起自动化处理。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.api.assignments import _default_auto_submit, _task_to_info
from app.api.deps import require_confirmed
from app.core.storage import normalize_owner_uid, notices_store, tasks_store
from app.models.schemas import Notice, RunNoticeRequest, TaskInfo
from app.services.notice_worker import start_notice_task
from app.services.remote_cache import get_or_fetch
from app.services.session import build_client, session_manager

router = APIRouter()


def _uid(token: str) -> str:
    return normalize_owner_uid(session_manager.user_uid(token) or token)


async def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


@router.get("", response_model=list[Notice])
async def list_notices(
    refresh: bool = False,
    token: str = Depends(require_confirmed),
) -> list[Notice]:
    uid = _uid(token)
    scoped_notices = notices_store.for_user(uid)
    async def _fetch_notices() -> list[dict[str, Any]]:
        data = session_manager.get(token) or {}
        client = build_client(data)
        try:
            notices = await client.list_notices()
        finally:
            await _close(client)
        payload = [n.model_dump() for n in notices]
        # 缓存，供发起自动化时按 id 取回
        for n in notices:
            scoped_notices.save(n.notice_id, n.model_dump())
        return payload

    cached = await get_or_fetch("notices", token, _fetch_notices, force=refresh)
    return [Notice(**n) for n in (cached or [])]


@router.post("/{notice_id}/run", response_model=TaskInfo)
async def run_notice(
    notice_id: str,
    req: RunNoticeRequest,
    token: str = Depends(require_confirmed),
) -> TaskInfo:
    uid = _uid(token)
    cached = notices_store.for_user(uid).load(notice_id)
    if not cached:
        raise HTTPException(status_code=404, detail="通知不存在，请先刷新列表")
    notice = Notice(**cached)
    auto_submit = req.auto_submit if req.auto_submit is not None else _default_auto_submit(uid)
    task_id = await start_notice_task(notice, token, auto_submit, uid=uid)
    data = tasks_store.for_user(uid).load(task_id) or {}
    return _task_to_info(data)

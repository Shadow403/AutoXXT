"""收件箱通知接口：通知列表、发起自动化处理。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.api.assignments import _default_auto_submit, _task_to_info
from app.api.deps import require_confirmed
from app.core.storage import assignments_store, config_store, normalize_owner_uid, notices_store, tasks_store
from app.models.schemas import Notice, RunNoticeRequest, TaskInfo
from app.services.notice_processor import classify_exam_notice, enrich_notice, enrich_notices
from app.services.notice_worker import start_notice_task
from app.services.remote_cache import get_or_fetch
from app.services.session import build_client, session_manager

router = APIRouter()


def _uid(token: str) -> str:
    return normalize_owner_uid(session_manager.user_uid(token) or token)


def _read_ids(uid: str) -> set[str]:
    raw = config_store.for_user(uid).load("notice_read_ids")
    if isinstance(raw, dict):
        values = raw.get("ids")
        if isinstance(values, list):
            return {str(x) for x in values if x}
    elif isinstance(raw, list):
        return {str(x) for x in raw if x}
    return set()


def _save_read_ids(uid: str, ids: set[str]) -> None:
    # DatabaseStore.save 只接受 dict；已读 ID 列表放入 ids 字段持久化
    config_store.for_user(uid).save("notice_read_ids", {"ids": sorted(ids)})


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
    notice_list = [Notice(**n) for n in (cached or [])]
    # 本地已读状态合并：学习通远端刷新可能仍返回未读，收件中心以本地已读记录为准
    read_ids = _read_ids(uid)
    for n in notice_list:
        if n.notice_id in read_ids:
            n.is_read = True
    # 关联「作业列表」的最新状态；考试通知则判断是否可在电脑端开始作答
    assignments: list[Any] = []
    try:
        from app.api.assignments import list_assignments

        assignments = await list_assignments(None, refresh, token)
    except Exception:  # noqa: BLE001
        # 远端/作业列表暂时不可用时，退回本地已缓存作业，避免影响通知列表返回
        try:
            scoped_assignments = assignments_store.for_user(uid)
            for key in scoped_assignments.keys():
                row = scoped_assignments.load(key)
                if isinstance(row, dict):
                    assignments.append(row)
        except Exception:  # noqa: BLE001
            assignments = []
    return enrich_notices(notice_list, assignments)


@router.post("/{notice_id}/read", response_model=Notice)
async def mark_notice_read(
    notice_id: str,
    token: str = Depends(require_confirmed),
) -> Notice:
    """将通知标记为已读并持久化到当前账号（收件中心打开详情/执行操作时调用）。"""
    uid = _uid(token)
    scoped_notices = notices_store.for_user(uid)
    cached = scoped_notices.load(notice_id)
    if not cached:
        raise HTTPException(status_code=404, detail="通知不存在，请先刷新列表")
    notice = Notice(**cached)
    notice.is_read = True
    scoped_notices.save(notice_id, notice.model_dump())
    ids = _read_ids(uid)
    if notice_id not in ids:
        ids.add(notice_id)
        _save_read_ids(uid, ids)
    return enrich_notice(notice, [])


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
    if notice.is_exam or notice.type_name == "考试":
        notice.is_exam = True
        _state, message = classify_exam_notice(notice)
        raise HTTPException(
            status_code=400,
            detail=message or "考试请前往学习通电脑端或手机端完成作答，收件中心不自动代考",
        )
    auto_submit = req.auto_submit if req.auto_submit is not None else _default_auto_submit(uid)
    task_id = await start_notice_task(notice, token, auto_submit, uid=uid)
    data = tasks_store.for_user(uid).load(task_id) or {}
    return _task_to_info(data)

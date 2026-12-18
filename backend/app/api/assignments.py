"""作业与任务接口：作业列表、发起 AI 代做、审核与提交。"""
from __future__ import annotations

import asyncio
import uuid as uuidlib
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from app.api.deps import require_confirmed
from app.core.settings import get_settings
from app.core.storage import assignments_store, config_store, normalize_owner_uid, notices_store, tasks_store
from app.models.schemas import (
    Assignment,
    Question,
    ReviewRequest,
    RunTaskRequest,
    SubmissionFile,
    TaskInfo,
    TaskStatus,
    WorkAttachment,
    WorkDetail,
)
from app.services.ai_worker import _do_submit, run_assignment_task, start_task
from app.services.remote_cache import get_or_fetch, save_cache
from app.services.session import build_client, session_manager
from app.services.templates import list_templates as list_assignment_templates
from app.services.text_normalize import normalize_data

router = APIRouter()
tasks_router = APIRouter()


async def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


def _task_to_info(data: dict[str, Any]) -> TaskInfo:
    data = normalize_data(data)
    answers = [Question(**q) for q in data.get("answers", [])]
    return TaskInfo(
        task_id=data["task_id"],
        assignment_id=data["assignment_id"],
        assignment_title=data["assignment_title"],
        course_name=data["course_name"],
        status=TaskStatus(data["status"]),
        auto_submit=data.get("auto_submit", False),
        total_questions=data.get("total_questions", len(answers)),
        answers=answers,
        report_id=data.get("report_id"),
        error=data.get("error"),
        progress=data.get("progress", {}),
        required_formats=list(data.get("required_formats", []) or []),
        submission_requirement=data.get("submission_requirement", ""),
        submission_files=[
            SubmissionFile(**f) for f in data.get("submission_files", []) if isinstance(f, dict)
        ],
        created_at=datetime.fromisoformat(data["created_at"]),
        updated_at=datetime.fromisoformat(data["updated_at"]),
    )


def _uid(token: str) -> str:
    """当前请求所属学习通账号 uid（用户文档隔离主键）。"""
    return normalize_owner_uid(session_manager.user_uid(token) or token)


_NON_ACTIONABLE_STATUS_WORDS = {"已完成", "待批阅", "已提交", "审核中"}


def _actionable_status(status: Any) -> bool:
    return str(status or "").strip() not in _NON_ACTIONABLE_STATUS_WORDS


def _mark_assignment_submitted(scoped_assignments: Any, assignment_id: str) -> None:
    """提交成功后把作业缓存状态推进为待批阅；已批阅/已完成的不要回退。"""
    try:
        data = scoped_assignments.load(assignment_id)
        if not isinstance(data, dict):
            return
        current = str(data.get("status") or "")
        if any(word in current for word in ("已完成", "已批阅", "已批改")):
            return
        data["status"] = "待批阅"
        scoped_assignments.save(assignment_id, data)
    except Exception:  # noqa: BLE001
        pass


def _default_auto_submit(uid: str = "legacy") -> bool:
    """全局自动提交开关（默认取配置，可被运行时设置覆盖）。"""
    cfg = config_store.for_user(uid).load("global")
    if cfg is not None and "auto_submit" in cfg:
        return bool(cfg["auto_submit"])
    return get_settings().auto_submit_default


@router.get("", response_model=list[Assignment])
async def list_assignments(
    course_id: str | None = None,
    refresh: bool = False,
    token: str = Depends(require_confirmed),
) -> list[Assignment]:
    uid = _uid(token)

    async def _fetch_assignments() -> list[dict[str, Any]]:
        data = session_manager.get(token) or {}
        client = build_client(data)
        notices_payload: list[dict[str, Any]] | None = None
        known_deadlines: dict[str, str] = {}
        try:
            prev_store = assignments_store.for_user(uid)
            for prev_key in prev_store.keys():
                prev = prev_store.load(prev_key) or {}
                deadline = str(prev.get("deadline") or "").strip()
                prev_aid = str(prev.get("assignment_id") or prev_key)
                if deadline and prev_aid:
                    known_deadlines[prev_aid] = deadline
        except Exception:  # noqa: BLE001
            known_deadlines = {}
        try:
            assignments = await client.list_assignments()
            # 列表里已截止的作业不显示倒计时，需从详情页补全截止时间，供前端显示「已截止」
            resolve_deadlines = getattr(client, "resolve_missing_deadlines", None)
            if callable(resolve_deadlines):
                try:
                    try:
                        await resolve_deadlines(assignments, known_deadlines=known_deadlines)
                    except TypeError:
                        await resolve_deadlines(assignments)
                except Exception as exc:  # noqa: BLE001
                    from app.utils.logger import logger

                    logger.warning("补全作业截止时间失败：{}", exc)
            # 用收件箱「作业开始」通知反查作业创建时间，同时预热通知缓存
            publish: dict[str, str] = {}
            try:
                notices = await client.list_notices()
                publish = {
                    n.work_id: n.publish_time
                    for n in notices
                    if n.work_id and n.publish_time
                }
                notices_payload = [n.model_dump() for n in notices]
            except Exception:  # noqa: BLE001
                pass
        finally:
            await _close(client)

        # 防御：任何没有有效 assignment_id 的非标准条目都不能写库（否则 DatabaseStore 报 500）
        assignments = [a for a in assignments if str(a.assignment_id or "").strip()]
        for a in assignments:
            a.created_at = publish.get(a.assignment_id, "")
        scoped_assignments = assignments_store.for_user(uid)
        for a in assignments:
            scoped_assignments.save(a.assignment_id, a.model_dump())
        if notices_payload is not None:
            try:
                for n in notices_payload:
                    notice_id = str(n.get("notice_id") or "")
                    if notice_id:
                        notices_store.for_user(uid).save(notice_id, n)
                save_cache("notices", token, notices_payload)
            except Exception as exc:  # noqa: BLE001
                from app.utils.logger import logger

                logger.warning("预热通知缓存失败：{}", exc)
        return [a.model_dump() for a in assignments]

    cached = await get_or_fetch("assignments", token, _fetch_assignments, force=refresh)
    assignments = [Assignment(**normalize_data(item)) for item in (cached or [])]
    if course_id:
        assignments = [a for a in assignments if a.course_id == course_id]

    return assignments


@router.get("/{assignment_id}/detail", response_model=WorkDetail)
async def get_assignment_detail(
    assignment_id: str,
    refresh: bool = False,
    token: str = Depends(require_confirmed),
) -> WorkDetail:
    """查看作业详情：优先从本地缓存返回，过期时后台刷新。"""
    uid = _uid(token)
    scoped_assignments = assignments_store.for_user(uid)
    cached = scoped_assignments.load(assignment_id)
    if cached is None:
        # 缓存未命中则通过作业列表缓存/远端拉取查找
        assignments = await list_assignments(None, False, token)
        match = next((a for a in assignments if a.assignment_id == assignment_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail="作业不存在")
        assignment = match
        scoped_assignments.save(assignment.assignment_id, assignment.model_dump())
    else:
        assignment = Assignment(**normalize_data(cached))

    if not assignment.url:
        raise HTTPException(status_code=400, detail="该作业缺少详情链接")

    async def _fetch_detail() -> dict[str, Any]:
        data = session_manager.get(token) or {}
        client = build_client(data)
        try:
            detail = await client.get_work_detail(assignment.url)
        finally:
            await _close(client)
        questions = [
            q.model_dump() if hasattr(q, "model_dump") else q
            for q in detail.get("questions", [])
        ]
        attachments = [
            a.model_dump() if hasattr(a, "model_dump") else a
            for a in detail.get("attachments", [])
        ]
        return {
            "questions": questions,
            "attachments": attachments,
        }

    cached_detail = await get_or_fetch(
        f"work_detail_{assignment_id}",
        token,
        _fetch_detail,
        force=refresh,
    )

    detail = normalize_data(cached_detail or {})
    detail_questions = detail.get("questions", [])
    detail_attachments = detail.get("attachments", [])
    return WorkDetail(
        assignment_id=assignment.assignment_id,
        title=assignment.title,
        course_name=assignment.course_name,
        questions=detail_questions,
        attachments=detail_attachments,
    )


@router.get("/{assignment_id}/grade")
async def get_assignment_grade(
    assignment_id: str,
    token: str = Depends(require_confirmed),
) -> dict[str, Any]:
    """读取已提交作业的学习通成绩、每题批阅情况与审批进度。"""
    uid = _uid(token)
    scoped_assignments = assignments_store.for_user(uid)
    cached = scoped_assignments.load(assignment_id)
    if cached is None:
        assignments = await list_assignments(None, False, token)
        match = next((a for a in assignments if a.assignment_id == assignment_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail="作业不存在")
        assignment = match
        scoped_assignments.save(assignment.assignment_id, assignment.model_dump())
    else:
        assignment = Assignment(**normalize_data(cached))
    if not assignment.url:
        raise HTTPException(status_code=400, detail="该作业缺少详情链接")

    data = session_manager.get(token) or {}
    client = build_client(data)
    try:
        getter = getattr(client, "get_work_grade", None)
        if not callable(getter):
            return {
                "assignment_id": assignment_id,
                "available": False,
                "submitted": False,
                "reviewed": False,
                "status": "unavailable",
                "status_label": assignment.status,
                "assignment_status": assignment.status,
                "message": "当前为本地模拟模式，暂无学习通成绩与批阅信息。",
                "title": assignment.title,
                "total_score": None,
                "full_score": None,
                "score_text": "",
                "teacher_comment": "",
                "total_questions": 0,
                "questions": [],
                "summary": {},
                "progress": [],
            }
        result = await getter(assignment)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        from app.utils.logger import logger

        logger.exception("读取学习通成绩与批阅详情失败：{}", exc)
        raise HTTPException(status_code=502, detail=f"读取学习通成绩与批阅详情失败：{exc}")
    finally:
        await _close(client)

    if isinstance(result, dict):
        result.setdefault("assignment_id", assignment_id)
        new_status = str(result.get("assignment_status") or "")
        if result.get("submitted") and new_status and new_status != assignment.status:
            assignment.status = new_status
            scoped_assignments.save(assignment.assignment_id, assignment.model_dump())
    return result


@router.post("/run", response_model=TaskInfo)
async def run_assignment(
    req: RunTaskRequest,
    token: str = Depends(require_confirmed),
) -> TaskInfo:
    uid = _uid(token)
    scoped_assignments = assignments_store.for_user(uid)
    cached = scoped_assignments.load(req.assignment_id)
    if cached is None:
        data = session_manager.get(token) or {}
        client = build_client(data)
        try:
            assignments = await client.list_assignments()
        finally:
            await _close(client)
        match = next((a for a in assignments if a.assignment_id == req.assignment_id), None)
        if match is None:
            raise HTTPException(status_code=404, detail="作业不存在")
        assignment = match
        scoped_assignments.save(assignment.assignment_id, assignment.model_dump())
    else:
        assignment = Assignment(**normalize_data(cached))

    if not _actionable_status(assignment.status):
        raise HTTPException(status_code=400, detail="该作业已完成或待批阅，无需再次 AI 代做")

    if assignment.url:
        detail = await get_assignment_detail(assignment.assignment_id, False, token)
        assignment.questions = detail.questions
        assignment.attachments = detail.attachments

    auto_submit = req.auto_submit if req.auto_submit is not None else _default_auto_submit(uid)
    task_id = uuidlib.uuid4().hex
    start_task(assignment, token, auto_submit, task_id, uid=uid)
    data = tasks_store.for_user(uid).load(task_id) or {}
    return _task_to_info(data)


@tasks_router.get("", response_model=list[TaskInfo])
async def list_tasks(token: str = Depends(require_confirmed)) -> list[TaskInfo]:
    uid = _uid(token)
    scoped_tasks = tasks_store.for_user(uid)
    infos: list[TaskInfo] = []
    for key in scoped_tasks.keys():
        data = scoped_tasks.load(key)
        if data:
            infos.append(_task_to_info(data))
    infos.sort(key=lambda t: t.created_at, reverse=True)
    return infos


@tasks_router.get("/{task_id}", response_model=TaskInfo)
async def get_task(task_id: str, token: str = Depends(require_confirmed)) -> TaskInfo:
    data = tasks_store.for_user(_uid(token)).load(task_id)
    if not data:
        raise HTTPException(status_code=404, detail="任务不存在")
    return _task_to_info(data)


@tasks_router.post("/{task_id}/review", response_model=TaskInfo)
async def review_task(
    task_id: str,
    req: ReviewRequest,
    token: str = Depends(require_confirmed),
) -> TaskInfo:
    uid = _uid(token)
    scoped_tasks = tasks_store.for_user(uid)
    scoped_assignments = assignments_store.for_user(uid)
    data = scoped_tasks.load(task_id)
    if not data:
        raise HTTPException(status_code=404, detail="任务不存在")

    if req.action == "approve":
        assignment_data = scoped_assignments.load(data["assignment_id"])
        if not assignment_data:
            raise HTTPException(status_code=404, detail="作业不存在")
        assignment = Assignment(**normalize_data(assignment_data))
        questions = [Question(**q) for q in data.get("answers", [])]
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
            _mark_assignment_submitted(scoped_assignments, data["assignment_id"])
        else:
            data["status"] = TaskStatus.DONE.value
            data["error"] = result.get("message", "提交失败，请重试")
        data["updated_at"] = datetime.now().isoformat()
        scoped_tasks.save(task_id, data)
        return _task_to_info(data)

    if req.action == "reject":
        assignment = Assignment(**normalize_data(scoped_assignments.load(data["assignment_id"])))
        questions = data.get("assignment_questions") or []
        attachments = data.get("assignment_attachments") or []
        if questions:
            assignment.questions = [Question(**q) for q in questions]
        if attachments:
            assignment.attachments = [WorkAttachment(**a) for a in attachments]
        auto_submit = data.get("auto_submit", False)
        data["status"] = TaskStatus.PENDING.value
        data["error"] = None
        data["progress"] = {}
        data["updated_at"] = datetime.now().isoformat()
        scoped_tasks.save(task_id, data)
        asyncio.create_task(run_assignment_task(task_id, assignment, token, auto_submit))
        refreshed = scoped_tasks.load(task_id) or {}
        return _task_to_info(refreshed)

    raise HTTPException(status_code=400, detail="action 仅支持 approve / reject")

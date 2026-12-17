"""收件箱通知的自动化编排。

把一条作业类通知转换成可被 AI 代做引擎消费的 Assignment 并启动后台任务：
- 文件型：下载附件、抽取文本作为作答依据，AI 按文件要求生成作答内容；
- 在线答题：解析题目列表后交由 AI 逐题作答并（按开关）提交。
"""
from __future__ import annotations

import uuid as uuidlib
from typing import Any

from app.core.storage import assignments_store, normalize_owner_uid
from app.models.schemas import Assignment, Notice, NoticeKind, Question
from app.services.ai_worker import start_task
from app.services.notice_processor import (
    download_attachment,
    extract_file_text,
    notice_to_assignment,
)
from app.services.session import build_client, session_manager
from app.utils.logger import logger


async def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


def _resolve_online_questions(client: Any, notice: Notice) -> list[Question]:
    """解析在线答题的题目列表。

    Mock 客户端返回示例题目；真实客户端需接入作业详情接口
    （GET mooc2/work/detail 等，字段随学校变化），当前返回空并记录待办。
    """
    name = client.__class__.__name__
    if name == "MockChaoxingClient":
        return [
            Question(
                index=1,
                qtype="single",
                title="Which of the following words is a noun?",
                options=["run", "beautiful", "apple", "quickly"],
            ),
            Question(
                index=2,
                qtype="judge",
                title="The word 'read' can be both a verb and a noun.",
                options=["正确", "错误"],
            ),
            Question(
                index=3,
                qtype="short",
                title="Translate: 学习通 AI 自动代做",
            ),
        ]
    logger.warning("在线答题题目解析需接入作业详情接口（TODO）：{}", notice.url)
    return []


async def start_notice_task(
    notice: Notice, session_id: str, auto_submit: bool, *, uid: str | None = None
) -> str:
    """登记并启动一条通知的自动化任务，返回 task_id。"""
    session_data = session_manager.get(session_id) or {}
    uid = normalize_owner_uid(uid or session_data.get("uid") or session_id)
    cookies = session_data.get("cookies", [])

    assignment = notice_to_assignment(notice, notice.content)

    if notice.kind == NoticeKind.FILE:
        # 下载附件并抽取文本，作为 AI 作答的依据
        parts: list[str] = []
        for att in notice.attachments:
            path = await download_attachment(att, cookies)
            if path:
                parts.append(extract_file_text(path))
        if parts:
            requirements = notice.content + "\n\n【附件要求】\n" + "\n\n".join(parts)
            assignment = notice_to_assignment(notice, requirements)

    elif notice.kind == NoticeKind.ONLINE:
        client = build_client(session_data)
        try:
            questions = _resolve_online_questions(client, notice)
            if questions:
                assignment.questions = questions
        finally:
            await _close(client)

    assignments_store.for_user(uid).save(assignment.assignment_id, assignment.model_dump())
    task_id = uuidlib.uuid4().hex
    start_task(assignment, session_id, auto_submit, task_id, uid=uid)
    return task_id

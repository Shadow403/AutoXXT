"""服务重启后的中断任务恢复：继续剩余题目，而不是永远卡在代做中。"""
from __future__ import annotations

import asyncio

from app.core.storage import reports_store, tasks_store
from app.models.schemas import Assignment, Question
from app.services import ai_worker
from app.services.session import session_manager


class _FakeProvider(ai_worker.AIProvider):
    name = "fake"

    def __init__(self) -> None:
        self.persona = ""
        self.student_profile = {}
        self.answer_detail = 2
        self.answered_titles: list[str] = []

    async def generate_persona_prompt(self, profile_text: str) -> str:
        return ""

    async def chat_with_tools(self, messages, tools=None, temperature=0.2):
        return {"role": "assistant", "content": "在线作答即可，无需提交文件。", "tool_calls": []}

    async def answer(self, question, context, material=""):
        self.answered_titles.append(question.title)
        return f"新答案-{question.title}", 0.9

    async def fill_docx(self, context: str, material: str):
        return {"kind": "text", "answers": ["测试"]}


def _task_data(assignment: Assignment, *, status: str = "running", answers=None) -> dict:
    return {
        "task_id": "pytest-resume-task",
        "assignment_id": assignment.assignment_id,
        "assignment_title": assignment.title,
        "course_name": assignment.course_name,
        "status": status,
        "auto_submit": False,
        "total_questions": len(assignment.questions),
        "answers": answers or [],
        "report_id": None,
        "error": None,
        "submission_files": [],
        "assignment_questions": [q.model_dump() for q in assignment.questions],
        "assignment_attachments": [],
        "created_at": "2026-12-18T00:25:00",
        "updated_at": "2026-12-18T00:25:00",
    }


def test_resume_skips_saved_answers_and_only_answers_remaining(monkeypatch) -> None:
    task_id = "pytest-resume-normal"
    uid = "nosession"
    assignment = Assignment(
        assignment_id="pytest-resume-assignment",
        course_id="c1",
        course_name="测试课程",
        title="恢复测试",
        status="未提交",
        questions=[
            Question(index=1, qtype="short", title="第一题"),
            Question(index=2, qtype="short", title="第二题"),
        ],
    )
    saved = Question(
        index=1,
        qtype="short",
        title="第一题",
        answer="已保存答案",
        reason="旧解析",
        thinking="旧思考",
        confidence=0.8,
    )
    provider = _FakeProvider()
    monkeypatch.setattr(ai_worker, "get_provider", lambda: provider)

    async def _fake_collect(assign, session_id, task):
        return "", ""

    monkeypatch.setattr(ai_worker, "_collect_attachments", _fake_collect)
    try:
        tasks_store.for_user(uid).save(
            task_id,
            _task_data(assignment, answers=[saved.model_dump()]),
        )
        asyncio.run(
            ai_worker.run_assignment_task(
                task_id, assignment, "nosession", False, resume=True
            )
        )
        data = tasks_store.for_user(uid).load(task_id)
        assert provider.answered_titles == ["第二题"]
        assert data is not None
        assert data.get("status") in {"done", "submitted"}
        assert not data.get("error")
        answers = data.get("answers") or []
        assert len(answers) == 2
        assert answers[0]["answer"] == "已保存答案"
        assert answers[0]["thinking"] == "旧思考"
        assert answers[1]["answer"] == "新答案-第二题"
    finally:
        tasks_store.for_user(uid).delete(task_id)
        reports_store.for_user(uid).delete(task_id)


def test_resume_interrupted_tasks_schedules_pending_task(monkeypatch) -> None:
    uid = "pytest-resume-uid"
    task_id = "pytest-orphan-with-session"
    session_id = "pytest-resume-session"
    assignment = Assignment(
        assignment_id="pytest-orphan-assignment",
        course_id="c1",
        course_name="测试课程",
        title="第五次作业",
        status="未提交",
        questions=[Question(index=1, qtype="short", title="题目一")],
    )
    calls: list[tuple] = []

    async def _fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        await asyncio.sleep(0)

    monkeypatch.setattr(ai_worker, "run_assignment_task", _fake_run)
    try:
        session_manager.store.save(
            session_id,
            {"type": "password", "confirmed": True, "uid": uid, "nickname": "测试"},
        )
        tasks_store.for_user(uid).save(task_id, _task_data(assignment))

        async def _scenario() -> int:
            count = await ai_worker.resume_interrupted_tasks()
            await asyncio.sleep(0.05)
            return count

        resumed = asyncio.run(_scenario())
        assert resumed >= 1
        matched = [
            c for c in calls
            if c[0] and c[0][0] == task_id
        ]
        assert matched, "中断任务应被自动安排恢复"
        args, kwargs = matched[0]
        assert args[1].title == "第五次作业"
        assert args[2] == session_id
        assert kwargs.get("resume") is True
        data = tasks_store.for_user(uid).load(task_id)
        assert data is not None
        assert data.get("status") == "pending"
        assert data.get("error") is None
    finally:
        tasks_store.for_user(uid).delete(task_id)
        session_manager.store.delete(session_id)


def test_resume_interrupted_tasks_marks_failed_without_session(monkeypatch) -> None:
    uid = "pytest-no-session-uid"
    task_id = "pytest-orphan-no-session"
    assignment = Assignment(
        assignment_id="pytest-no-session-assignment",
        course_id="c1",
        title="无会话恢复测试",
        questions=[Question(index=1, qtype="short", title="题目一")],
    )

    async def _fake_run(*args, **kwargs):
        await asyncio.sleep(0)

    monkeypatch.setattr(ai_worker, "run_assignment_task", _fake_run)
    try:
        tasks_store.for_user(uid).save(task_id, _task_data(assignment))
        asyncio.run(ai_worker.resume_interrupted_tasks())
        data = tasks_store.for_user(uid).load(task_id)
        assert data is not None
        assert data.get("status") == "failed"
        assert "重新登录" in str(data.get("error") or "")
    finally:
        tasks_store.for_user(uid).delete(task_id)

"""回归：普通模板（无环境笔记）也必须调用 fill_docx，不能因 result 未赋值而失败。"""
from __future__ import annotations

import asyncio
from pathlib import Path

from app.core.storage import reports_store, tasks_store
from app.models.schemas import Assignment, Question
from app.services import ai_worker


class _FakeProvider(ai_worker.AIProvider):
    name = "fake"

    def __init__(self) -> None:
        self.persona = ""
        self.student_profile = {}
        self.answer_detail = 2
        self.fill_called = False

    async def generate_persona_prompt(self, profile_text: str) -> str:
        return ""

    async def chat_with_tools(self, messages, tools=None, temperature=0.2):
        return {"role": "assistant", "content": "在线作答即可，无需提交文件。", "tool_calls": []}

    async def answer(self, question, context, material=""):
        return "测试答案", 0.9

    async def fill_docx(self, context: str, material: str):
        self.fill_called = True
        return {"kind": "text", "answers": ["这是一段测试报告正文。"]}


def test_fill_docx_called_when_material_has_no_environment_notes(tmp_path: Path, monkeypatch) -> None:
    template = tmp_path / "模板.docx"
    template.write_bytes(b"dummy")
    provider = _FakeProvider()
    monkeypatch.setattr(ai_worker, "get_provider", lambda: provider)

    async def _fake_collect(assignment, session_id, task_id):
        return "个人成长报告模板，请写一篇个人总结，无特殊环境要求。", str(template)

    monkeypatch.setattr(ai_worker, "_collect_attachments", _fake_collect)
    # 环境笔记必须为空，才能复现原来 result 未赋值的问题
    assert ai_worker._environment_notes("个人成长报告模板，请写一篇个人总结。") == ""

    task_id = "pytest-docx-no-env-notes"
    uid = "pytest-docx-user"
    assignment = Assignment(
        assignment_id="pytest-docx-assignment",
        course_id="c1",
        course_name="测试课程",
        title="个人总结",
        status="未提交",
        questions=[Question(index=1, qtype="short", title="请根据附件完成本作业")],
    )
    try:
        asyncio.run(ai_worker.run_assignment_task(task_id, assignment, "nosession", False))
        data = tasks_store.for_user(uid).load(task_id)
        # 注意：run_assignment_task 内部 uid 取自 nosession，上面 uid 用于保持测试数据隔离
        if data is None:
            data = tasks_store.for_user("nosession").load(task_id)
        assert provider.fill_called is True
        assert data is not None
        assert data.get("status") in {"done", "submitted"}
        assert not data.get("error")
    finally:
        tasks_store.for_user(uid).delete(task_id)
        reports_store.for_user(uid).delete(task_id)
        tasks_store.for_user("nosession").delete(task_id)
        reports_store.for_user("nosession").delete(task_id)

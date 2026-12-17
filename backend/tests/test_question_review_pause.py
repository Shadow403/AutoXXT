"""每题作答完成后：最终思考内容已落盘并停留展示，再进入下一题。"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path

from app.core.settings import get_settings
from app.core.storage import reports_store, tasks_store
from app.models.schemas import Assignment, Question
from app.services import ai_worker


def test_each_question_holds_thinking_before_next(monkeypatch) -> None:
    monkeypatch.setenv("QUESTION_REVIEW_PAUSE_SECONDS", "0.25")
    get_settings.cache_clear()
    task_id = f"pytest_hold_{uuid.uuid4().hex[:8]}"
    scoped_tasks = tasks_store.for_user("nosession")
    scoped_reports = reports_store.for_user("nosession")

    class HoldProvider:
        name = "fake-hold"
        model = "fake-model"
        persona = ""
        student_profile = {}

        def set_student_context(self, persona="", profile=None):
            pass

        async def answer_detailed(self, question, context, material="", on_update=None):
            thinking = f"思考过程：{question.title}"
            if callable(on_update):
                on_update(thinking, "", "")
            await asyncio.sleep(0.01)
            if callable(on_update):
                on_update(thinking, f"答案{question.index}", f"原因{question.index}")
            return f"答案{question.index}", 0.9, f"原因{question.index}"

        async def chat_with_tools(self, messages, tools=None, temperature=0.2):
            return {"role": "assistant", "content": "普通在线题目，无需生成提交文件。"}

    assignment = Assignment(
        assignment_id="pytest-hold-a", course_id="c", course_name="课程", title="停留测试",
        questions=[
            Question(index=1, qtype="short", title="第一题"),
            Question(index=2, qtype="short", title="第二题"),
        ],
    )
    original_get_provider = ai_worker.get_provider
    ai_worker.get_provider = lambda: HoldProvider()
    try:
        async def run_and_watch():
            task = asyncio.create_task(
                ai_worker.run_assignment_task(task_id, assignment, "nosession", False)
            )
            hold_snapshots: dict[int, dict] = {}
            while not task.done():
                data = scoped_tasks.load(task_id) or {}
                progress = data.get("progress") or {}
                current = progress.get("current")
                if (
                    progress.get("stage") == "AI思考"
                    and progress.get("review_hold")
                    and isinstance(current, int)
                    and len(data.get("answers") or []) == current
                ):
                    hold_snapshots.setdefault(current, progress)
                await asyncio.sleep(0.02)
            await task
            return hold_snapshots

        holds = asyncio.run(run_and_watch())
        assert set(holds) == {1, 2}, holds
        assert "思考过程：第一题" in holds[1].get("thinking", "")
        assert holds[1].get("reason_preview") == "原因1"
        assert holds[1].get("message", "").find("稍候进入下一题") >= 0
        assert "思考过程：第二题" in holds[2].get("thinking", "")
        final_task = scoped_tasks.load(task_id) or {}
        assert final_task.get("progress", {}).get("stage") == "完成"
        final_answers = final_task.get("answers") or []
        assert len(final_answers) == 2
        # 思考过程必须随答案一起持久化，切到下一题后仍能保留展示，而不是只剩解答原因
        assert "思考过程：第一题" in final_answers[0].get("thinking", "")
        assert final_answers[0].get("reason") == "原因1"
        assert "思考过程：第二题" in final_answers[1].get("thinking", "")
        assert final_answers[1].get("reason") == "原因2"
    finally:
        ai_worker.get_provider = original_get_provider
        get_settings.cache_clear()
        scoped_tasks.delete(task_id)
        scoped_reports.delete(task_id)
        shutil.rmtree(Path(get_settings().data_dir) / "submissions" / task_id, ignore_errors=True)

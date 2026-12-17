"""AI 思考过程流式回调、解答原因持久化测试。"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path

from app.models.schemas import Assignment, Question
from app.services import ai_worker
from app.services.ai_worker import _parse_tagged_response
from app.core.storage import reports_store, tasks_store
from app.core.settings import get_settings


def test_parse_tagged_response_full_and_partial() -> None:
    thinking, answer, reason = _parse_tagged_response(
        "<thinking>先看题干关键信息，再排除明显错误选项。</thinking>"
        "<answer>B</answer>"
        "<reason>B 项与 AIGC 的实际能力范围一致。</reason>"
    )
    assert thinking == "先看题干关键信息，再排除明显错误选项。"
    assert answer == "B"
    assert reason == "B 项与 AIGC 的实际能力范围一致。"

    # 流式过程中只有未闭合的 thinking 标签
    thinking2, answer2, reason2 = _parse_tagged_response("<thinking>正在分析题干")
    assert thinking2 == "正在分析题干"
    assert reason2 == ""

    # 没按标签输出时，整段当答案
    thinking3, answer3, reason3 = _parse_tagged_response("普通答案正文")
    assert answer3 == "普通答案正文"
    assert thinking3 == "" and reason3 == ""


def test_worker_logs_live_thinking_and_saves_reason() -> None:
    task_id = f"pytest_stream_{uuid.uuid4().hex[:8]}"
    seen_progress: list[dict] = []
    scoped_tasks = tasks_store.for_user("nosession")
    scoped_reports = reports_store.for_user("nosession")

    class StreamingFakeProvider:
        name = "fake-stream"
        persona = ""
        student_profile = {}

        def set_student_context(self, persona="", profile=None):
            self.persona = persona

        async def answer_detailed(self, question, context, material="", on_update=None):
            on_update("先分析题干：这是 AIGC 概念题。", "", "")
            await asyncio.sleep(0.22)
            prog = (scoped_tasks.load(task_id) or {}).get("progress", {})
            seen_progress.append(dict(prog))
            on_update("再逐项排除：A、C、D 都与事实不符，选 B。", "", "")
            await asyncio.sleep(0.22)
            prog = (scoped_tasks.load(task_id) or {}).get("progress", {})
            seen_progress.append(dict(prog))
            return "B", 0.95, "AIGC 可生成多模态内容，B 项表述正确。"

        async def chat_with_tools(self, messages, tools=None, temperature=0.2):
            return {"role": "assistant", "content": "普通在线题目，无需生成提交文件。"}

    assignment = Assignment(
        assignment_id="pytest_stream_a",
        course_id="c1",
        course_name="人工智能应用导论",
        title="流式测试作业",
        questions=[
            Question(
                index=1,
                qtype="single",
                title="下列关于 AIGC 的说法正确的是？",
                options=["A. 只能文本", "B. 可生成多种模态", "C. 不需要数据", "D. 无法生成视频"],
            )
        ],
    )
    original_get_provider = ai_worker.get_provider
    ai_worker.get_provider = lambda: StreamingFakeProvider()
    try:
        asyncio.run(ai_worker.run_assignment_task(task_id, assignment, "nosession", False))
        task = scoped_tasks.load(task_id) or {}
        report = scoped_reports.load(task_id) or {}
        assert task.get("status") == "done", task.get("error")
        answers = task.get("answers", [])
        assert answers and answers[0]["answer"] == "B"
        assert answers[0]["reason"] == "AIGC 可生成多模态内容，B 项表述正确。"
        assert report.get("answers", [])[0]["reason"].startswith("AIGC")
        # 实时进度里确实写入了 thinking
        assert any("AIGC 概念题" in str(p.get("thinking", "")) for p in seen_progress)
        assert any("逐项排除" in str(p.get("thinking", "")) for p in seen_progress)
        assert all(p.get("stage") == "AI思考" for p in seen_progress)
        # 最终不应生成提交文件
        assert task.get("submission_files") == []
        assert task.get("required_formats") == []
    finally:
        ai_worker.get_provider = original_get_provider
        scoped_tasks.delete(task_id)
        scoped_reports.delete(task_id)
        shutil.rmtree(Path(get_settings().data_dir) / "submissions" / task_id, ignore_errors=True)

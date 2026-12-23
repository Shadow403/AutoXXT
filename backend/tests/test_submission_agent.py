"""AI 提交形式工具调用测试：固定工具 + 现场生成并执行脚本。"""
from __future__ import annotations

import asyncio
import shutil
import uuid
from pathlib import Path

from app.core.settings import get_settings
from app.models.schemas import Assignment, Question
from app.services.submission_agent import (
    _execute_tool,
    detect_authoritative_requirement,
    heuristic_detect_requirement,
    prepare_submission_files,
)

PERMISSION_REQ = (
    "自我成长报告:以个人为单位，在第17-18周内提交《自我成长报告》，"
    "要求突出本课的学习感受、促进成长的过程，不少于2500字。"
    "电子版命名为“姓名+学号”，在公布的日期内提交至学习通。注意：以PDF形式提交"
)


def _profile() -> dict:
    return {"name": "测试学生", "student_id": "202600000001"}


def _assignment(req: str = PERMISSION_REQ) -> Assignment:
    return Assignment(
        assignment_id="100000004",
        course_id="100000002",
        course_name="大学生心理健康教育",
        title="期末大报告",
        questions=[Question(index=1, qtype="short", title=req)],
    )


def _questions(req: str = PERMISSION_REQ) -> list[Question]:
    return [Question(index=1, qtype="short", title=req, answer="第一段内容。\n\n第二段内容。")]


class FakeProvider:
    name = "fake"

    def __init__(self, responses: list[dict]) -> None:
        self.responses = list(responses)

    async def chat_with_tools(self, messages, tools=None, temperature=0.2):
        self.last_messages = messages
        return self.responses.pop(0)


def test_heuristic_detects_pdf_and_name_rule() -> None:
    r = heuristic_detect_requirement(PERMISSION_REQ, _profile(), "期末大报告")
    assert r["formats"] == ["pdf"]
    assert r["filename_stem"] == "测试学生202600000001"
    assert "PDF" in r["description"] or "pdf" in r["description"]


def test_heuristic_ignores_negated_format() -> None:
    r = heuristic_detect_requirement("不要提交PDF，请以Word文档形式提交", _profile(), "作业")
    assert r["formats"] == ["docx"]


def test_question_format_overrides_conflicting_template_appendix() -> None:
    req = "请完成期末报告，注意：以PDF形式提交，命名为“姓名+学号”。"
    assignment = _assignment(req)
    questions = _questions(req)
    material = (
        "【学生上传的参考资料：自我成长报告模板.docx】\n"
        "附录：电子版为Word文档（.docx），文件命名为姓名+学号。"
    )
    r = detect_authoritative_requirement(assignment, questions, material, _profile())
    assert r["formats"] == ["pdf"]
    assert r["filename_stem"] == "测试学生202600000001"


def test_ai_tool_call_creates_named_markdown_file() -> None:
    import json

    req = "请完成课程总结，以 Markdown 格式提交，电子版命名为“姓名+学号”。"
    task_id = f"pytest_agent_{uuid.uuid4().hex[:8]}"
    responses = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_decision",
                    "type": "function",
                    "function": {
                        "name": "declare_submission_decision",
                        "arguments": json.dumps(
                            {
                                "requires_files": True,
                                "formats": ["md"],
                                "reason": "作业要求以 Markdown 格式提交",
                            },
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_profile",
                    "type": "function",
                    "function": {"name": "get_student_profile", "arguments": "{}"},
                }
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_create",
                    "type": "function",
                    "function": {
                        "name": "create_submission_file",
                        "arguments": (
                            '{"format":"md","filename":"测试学生202600000001.md",'
                            '"title":"课程总结","reason":"作业要求 Markdown 且按姓名+学号命名"}'
                        ),
                    },
                }
            ],
        },
        {"role": "assistant", "content": "已生成课程总结的 Markdown 文件。"},
    ]
    provider = FakeProvider(responses)
    try:
        result = asyncio.run(
            prepare_submission_files(
                provider=provider,
                assignment=_assignment(req),
                questions=_questions(req),
                task_id=task_id,
                profile=_profile(),
            )
        )
        assert len(result["files"]) == 1
        f = result["files"][0]
        assert f["format"] == "md"
        assert f["filename"] == "测试学生202600000001.md"
        assert Path(f["path"]).exists()
        assert "已生成" in result["requirement"]
        # 传给 AI 的工具结果中包含学生档案和创建结果
        tool_messages = [m for m in provider.last_messages if m.get("role") == "tool"]
        assert any("测试学生" in m["content"] for m in tool_messages)
        assert any("测试学生202600000001.md" in m["content"] for m in tool_messages)
    finally:
        shutil.rmtree(Path(get_settings().data_dir) / "submissions" / task_id, ignore_errors=True)


def test_extra_intermediate_format_is_removed_and_deleted() -> None:
    req = "请完成课程总结，以 Markdown 格式提交，电子版命名为“姓名+学号”。"
    task_id = f"pytest_filter_{uuid.uuid4().hex[:8]}"
    responses = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_docx",
                    "type": "function",
                    "function": {
                        "name": "create_submission_file",
                        "arguments": '{"format":"docx","filename":"草稿.docx","title":"课程总结"}',
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_md",
                    "type": "function",
                    "function": {
                        "name": "create_submission_file",
                        "arguments": '{"format":"md","filename":"测试学生202600000001.md","title":"课程总结"}',
                    },
                }
            ],
        },
        {"role": "assistant", "content": "已生成 Markdown 提交文件。"},
    ]
    provider = FakeProvider(responses)
    out_dir = Path(get_settings().data_dir) / "submissions" / task_id
    try:
        result = asyncio.run(
            prepare_submission_files(
                provider=provider,
                assignment=_assignment(req),
                questions=_questions(req),
                task_id=task_id,
                profile=_profile(),
            )
        )
        assert len(result["files"]) == 1
        assert result["files"][0]["format"] == "md"
        assert result["files"][0]["filename"] == "测试学生202600000001.md"
        assert len(result["removed_files"]) == 1
        removed = result["removed_files"][0]
        assert removed["format"] == "docx"
        assert not Path(removed["path"]).exists()
        assert not (out_dir / "草稿.docx").exists()
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def test_ai_generated_script_executes_and_registers_custom_html() -> None:
    req = "请把报告生成为可打印的 HTML 网页，文件命名为“个人报告.html”。"
    task_id = f"pytest_script_{uuid.uuid4().hex[:8]}"
    code = (
        "import os, json\n"
        "content = open(os.environ['SUBMISSION_CONTENT_PATH'], encoding='utf-8').read()\n"
        "profile = json.load(open(os.environ['SUBMISSION_PROFILE_PATH'], encoding='utf-8'))\n"
        "out = os.path.join(os.environ['SUBMISSION_DIR'], '个人报告.html')\n"
        "with open(out, 'w', encoding='utf-8') as f:\n"
        "    f.write('<!doctype html><meta charset=\"utf-8\"><h1>' + profile['name'] + '</h1><p>' + content + '</p>')\n"
        "print('generated', out)\n"
    )
    import json

    responses = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_decision",
                    "type": "function",
                    "function": {
                        "name": "declare_submission_decision",
                        "arguments": json.dumps(
                            {
                                "requires_files": True,
                                "formats": ["html"],
                                "reason": "题目要求生成可打印 HTML 文件",
                            },
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_script",
                    "type": "function",
                    "function": {
                        "name": "run_submission_script",
                        "arguments": json.dumps(
                            {"code": code, "purpose": "生成自定义 HTML 作业文件"},
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        },
        {"role": "assistant", "content": "已按自定义 HTML 要求生成文件。"},
    ]
    provider = FakeProvider(responses)
    try:
        result = asyncio.run(
            prepare_submission_files(
                provider=provider,
                assignment=_assignment(req),
                questions=_questions(req),
                task_id=task_id,
                profile=_profile(),
            )
        )
        assert len(result["files"]) == 1
        f = result["files"][0]
        assert f["format"] == "html"
        assert f["filename"] == "个人报告.html"
        html_text = Path(f["path"]).read_text(encoding="utf-8")
        assert "测试学生" in html_text
        assert "第一段内容" in html_text
        ev = result["tool_events"][1]
        assert ev["name"] == "run_submission_script"
        assert ev["result"]["exit_code"] == 0
        assert "generated" in ev["result"]["stdout"]
        assert result["fallback_used"] is False
    finally:
        shutil.rmtree(Path(get_settings().data_dir) / "submissions" / task_id, ignore_errors=True)


def test_uploaded_template_written_to_ai_context() -> None:
    req = "请参考老师提供的模板完成课程论文。"
    task_id = f"pytest_template_{uuid.uuid4().hex[:8]}"
    provider = FakeProvider([{"role": "assistant", "content": "已参考模板要求，在线作答即可。"}])
    templates = [
        {
            "template_id": "tpl-1",
            "assignment_id": "100000004",
            "filename": "示例模板.txt",
            "content": "模板正文：请用第一人称写 800 字，以 PDF 提交。".encode("utf-8"),
            "content_type": "text/plain",
            "size": 45,
            "extracted_text": "模板正文：请用第一人称写 800 字，以 PDF 提交。",
        }
    ]
    out_dir = Path(get_settings().data_dir) / "submissions" / task_id
    try:
        result = asyncio.run(
            prepare_submission_files(
                provider=provider,
                assignment=_assignment(req),
                questions=_questions(req),
                task_id=task_id,
                material="【学生上传的参考资料：示例模板.txt】\n模板正文：请用第一人称写 800 字，以 PDF 提交。",
                templates=templates,
            )
        )
        assert result["used_ai"] is True
        copied = out_dir / ".context" / "templates" / "1_示例模板.txt"
        assert copied.exists()
        assert "第一人称" in copied.read_text(encoding="utf-8")
        import json

        assignment_ctx = json.loads(
            (out_dir / ".context" / "assignment.json").read_text(encoding="utf-8")
        )
        assert assignment_ctx["templates"][0]["filename"] == "示例模板.txt"
        assert Path(assignment_ctx["templates"][0]["path"]).exists()
        # 模板文本要求 PDF，AI 未调用工具 → 兜底仍应生成 PDF
        assert len(result["files"]) == 1
        assert result["files"][0]["format"] == "pdf"
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def test_create_submission_file_can_convert_generated_docx_to_pdf(tmp_path) -> None:
    """模拟 AI 先用脚本生成 docx，再调用内置工具转 PDF；应自然换行且无行首标点。"""
    import docx
    from pypdf import PdfReader

    from app.services.submission_files import _find_browser
    from app.services.student_profile import load_student_profile

    if _find_browser() is None:
        import pytest

        pytest.skip("No Edge/Chrome browser available")

    document = docx.Document()
    document.add_heading("自我成长报告", level=1)
    for paragraph in [
        "在选修这门课之前，我对“心理健康”四个字的理解其实很狭窄。",
        "我以为它无非就是讲一些情绪调节的小技巧，或者告诉我们要“想开一点”“乐观一点”，甚至隐隐觉得这类课程不过是走个形式。",
        "然而，十七八周的学习下来，我发现自己当初的判断是多么肤浅。这门课没有给我灌鸡汤，也没有要求我必须成为一个“积极向上”的人。",
    ]:
        document.add_paragraph(paragraph)
    document.save(str(tmp_path / "报告.docx"))

    ctx = {
        "profile": load_student_profile(),
        "assignment": _assignment("请按要求提交 PDF 报告"),
        "questions": _questions("请按要求提交 PDF 报告"),
        "content_md": "正文",
        "out_dir": tmp_path,
        "context_dir": tmp_path / ".context",
        "source_docx_path": "",
        "files": [],
        "tool_call_id": "tc_pdf_convert",
        "script_counter": 0,
    }
    result = asyncio.run(
        _execute_tool(
            "create_submission_file",
            {
                "format": "pdf",
                "filename": "测试学生202600000001.pdf",
                "title": "期末大报告",
                "source_file": "报告.docx",
            },
            ctx,
        )
    )
    assert result["ok"] is True, result
    assert result["file"]["filename"] == "测试学生202600000001.pdf"
    meta = ctx["files"][0]
    reader = PdfReader(meta["path"])
    raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    assert lines
    assert "自我成长报告" in raw.replace(" ", "")
    assert not [line for line in lines if line[0] in "。，、；：？！）》」』】”’…—"]


def test_online_qa_without_decision_discards_ai_generated_file() -> None:
    """普通在线题目：AI 误按常规生成 Word，也必须被清理，不能当提交文件。"""
    import json

    req = "下列关于AIGC（人工智能生成内容）的说法，正确的是（ ）。"
    task_id = f"pytest_online_{uuid.uuid4().hex[:8]}"
    responses = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_create",
                    "type": "function",
                    "function": {
                        "name": "create_submission_file",
                        "arguments": json.dumps(
                            {"format": "docx", "filename": "作业.docx", "title": "第五次作业"},
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": "题目没有规定文件格式，我按常规做法生成了 Word 文档。",
        },
    ]
    out_dir = Path(get_settings().data_dir) / "submissions" / task_id
    try:
        result = asyncio.run(
            prepare_submission_files(
                provider=FakeProvider(responses),
                assignment=_assignment(req),
                questions=_questions(req),
                task_id=task_id,
            )
        )
        assert result["files"] == []
        assert len(result["removed_files"]) == 1
        assert not Path(result["removed_files"][0]["path"]).exists()
        assert not (out_dir / "作业.docx").exists()
        assert "无需" in result["requirement"]
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def test_declared_no_files_blocks_generation_and_cleans_up() -> None:
    import json

    req = "这是 30 道在线选择题、填空题和简答题。"
    task_id = f"pytest_online_{uuid.uuid4().hex[:8]}"
    responses = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_decision",
                    "type": "function",
                    "function": {
                        "name": "declare_submission_decision",
                        "arguments": json.dumps(
                            {
                                "requires_files": False,
                                "formats": [],
                                "reason": "这是30道在线题目，没有文件格式要求，直接在线作答。",
                            },
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_create",
                    "type": "function",
                    "function": {
                        "name": "create_submission_file",
                        "arguments": json.dumps(
                            {"format": "docx", "filename": "作业.docx", "title": "第五次作业"},
                            ensure_ascii=False,
                        ),
                    },
                }
            ],
        },
        {"role": "assistant", "content": "无需生成文件，在线作答即可。"},
    ]
    out_dir = Path(get_settings().data_dir) / "submissions" / task_id
    try:
        result = asyncio.run(
            prepare_submission_files(
                provider=FakeProvider(responses),
                assignment=_assignment(req),
                questions=_questions(req),
                task_id=task_id,
            )
        )
        assert result["files"] == []
        assert not (out_dir / "作业.docx").exists()
        assert "在线题目" in result["requirement"]
        create_event = next(
            e for e in result["tool_events"] if e["name"] == "create_submission_file"
        )
        assert create_event["result"]["ok"] is False
        assert "无需" in create_event["result"]["error"]
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)

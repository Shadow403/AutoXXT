"""报告/预览文本规范化：方框、勾选、Emoji 等缺字符号转为可读文本或移除。"""
from __future__ import annotations

import docx

from app.models.schemas import Assignment, Question
from app.services.docx_report import _set_para_text, build_qa_docx
from app.services.report_gen import generate_report
from app.services.submission_files import markdown_to_html_fragment
from app.services.text_normalize import normalize_data, normalize_text, strip_answer_prefix


def test_checkbox_and_symbol_replacement() -> None:
    raw = (
        "提交前检查： □ 主题或目的明确\n"
        "☑ 已检查 ✅\n"
        "■ 实心方块 ⭐ 星星 ● 圆点\n"
        "异常：\ufffd 私用\ue000 零宽\u200b 控制\x07\n"
        "保留：中文 English **Markdown** 正常→箭头 A≤B ×÷ …"
    )
    out = normalize_text(raw)
    assert "提交前检查： [ ] 主题或目的明确" in out
    assert "[√] 已检查 [√]" in out
    assert "[x] 实心方块 * 星星 · 圆点" in out
    for bad in ["□", "☐", "■", "☑", "✓", "✔", "✗", "✘", "✅", "❌", "⭐", "★", "\ufffd", "\ue000", "\u200b", "\x07"]:
        assert bad not in out, repr(bad)
    assert "中文 English **Markdown** 正常→箭头 A≤B ×÷ …" in out
    # 重复的「答：」前缀统一收敛
    assert normalize_text("答：答：主组（私有组）") == "答：主组（私有组）"
    assert normalize_text("答: 答: 提示") == "答: 提示"
    assert strip_answer_prefix("答：答：答案正文") == "答案正文"
    assert strip_answer_prefix("答: 答案正文") == "答案正文"


def test_normalize_data_recurses_dicts_and_lists() -> None:
    data = {"title": "检查 □ 主题", "nested": [{"answer": "完成 ✅", "n": 1}], "flag": True, "none": None}
    out = normalize_data(data)
    assert out["title"] == "检查 [ ] 主题"
    assert out["nested"][0]["answer"] == "完成 [√]"
    assert out["nested"][0]["n"] == 1 and out["flag"] is True and out["none"] is None


def test_generate_report_normalizes_titles_answers_and_markdown() -> None:
    assignment = Assignment(
        assignment_id="a1",
        course_id="c1",
        course_name="课程 □ 名称",
        title="作业 ✅ 标题",
        status="未提交",
    )
    questions = [
        Question(
            index=1,
            qtype="short",
            title="提交前检查： □ 主题 ⭐ 重点",
            answer="答案 ✅ 检查 □ 完成",
        )
    ]
    report = generate_report(
        assignment,
        questions,
        task_id="t1",
        provider="mock",
        model="m",
        elapsed=1.2,
        auto_submit=False,
    )
    all_text = str(report)
    for bad in ["□", "✅", "⭐", "\ufffd", "\ue000"]:
        assert bad not in all_text, bad
    assert "作业 [√] 标题" in report["assignment_title"]
    assert "课程 [ ] 名称" in report["course_name"]
    assert "提交前检查： [ ] 主题 * 重点" in report["markdown"]
    assert "答案 [√] 检查 [ ] 完成" in report["markdown"]
    assert report["answers"][0]["title"] == "提交前检查： [ ] 主题 * 重点"


def test_docx_and_markdown_html_render_paths_normalize_symbols() -> None:
    d = docx.Document()
    p = d.add_paragraph()
    _set_para_text(p, "提交前检查： □ 主题 ✅ 重要")
    assert p.text == "提交前检查： [ ] 主题 [√] 重要"

    html = markdown_to_html_fragment("提交前检查： □ 主题 ✅ 重要\n- ● 项")
    assert "□" not in html and "✅" not in html and "●" not in html
    assert "[ ] 主题 [√] 重要" in html


def test_build_qa_docx_strips_duplicate_answer_prefix(tmp_path) -> None:
    template = tmp_path / "template.docx"
    out = tmp_path / "out.docx"
    doc = docx.Document()
    doc.add_paragraph("1、Linux 系统中 passwd 文件的作用是什么？")
    doc.add_paragraph("答：")
    doc.add_paragraph("2、什么是主组和附加组？")
    doc.add_paragraph("答：")
    doc.save(template)

    build_qa_docx(
        template,
        ["答：答：/etc/passwd 保存用户基本账户信息。", "答: 主组是用户的主组。"],
        out_path=out,
        student_id="202600010001",
        student_name="张三",
    )
    result = docx.Document(out)
    answers = [p.text for p in result.paragraphs if p.text.startswith("答")]
    assert answers == ["答：/etc/passwd 保存用户基本账户信息。", "答：主组是用户的主组。"]
    assert all("答：答：" not in p.text for p in result.paragraphs)

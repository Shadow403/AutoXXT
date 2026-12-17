"""提交文件生成测试：TXT/Markdown/DOCX/PDF 与文件名规则。"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.services.submission_files import (
    _find_browser,
    build_docx_document,
    create_submission_file,
    markdown_to_html_fragment,
    normalize_format,
    sanitize_filename,
)


def _profile() -> dict:
    return {
        "name": "测试学生",
        "student_id": "202600000001",
        "school": "示例大学",
        "major": "网络工程",
    }


def test_normalize_format() -> None:
    assert normalize_format("PDF") == "pdf"
    assert normalize_format("Word") == "docx"
    assert normalize_format("txt") == "txt"
    assert normalize_format("markdown") == "md"
    with pytest.raises(ValueError):
        normalize_format("xyz")


def test_sanitize_filename() -> None:
    assert sanitize_filename('a/b:c*?"<>|') == "a-b-c"
    assert sanitize_filename("  ") == "作业"
    assert sanitize_filename("测试学生202600000001.pdf") == "测试学生202600000001.pdf"


def test_markdown_to_html_fragment() -> None:
    out = markdown_to_html_fragment("# 标题\n\n正文 **加粗** 与 <tag>\n\n- 列表1\n- 列表2")
    assert "<h2>标题</h2>" in out
    assert "<strong>加粗</strong>" in out
    assert "&lt;tag&gt;" in out
    assert "<li>列表1</li>" in out


def test_markdown_soft_linebreaks_do_not_force_leading_punctuation() -> None:
    # 模型常在标点前折行；单换行必须合并成自然段落，不能变成 <br>
    out = markdown_to_html_fragment("第一个句子\n。第二句话\n，第三句话\n；第四句话\n？最后")
    assert "<br>" not in out
    assert out == "<p>第一个句子。第二句话，第三句话；第四句话？最后</p>"


def test_markdown_english_soft_lines_join_with_space() -> None:
    out = markdown_to_html_fragment("Hello\nworld\nfrom AI")
    assert out == "<p>Hello world from AI</p>"


def test_txt_named_by_student(tmp_path: Path) -> None:
    meta = asyncio.run(
        create_submission_file(
            fmt="txt",
            filename="姓名+学号",
            title="期末大报告",
            content="正文内容",
            profile=_profile(),
            out_dir=tmp_path,
        )
    )
    assert meta["filename"] == "测试学生202600000001.txt"
    p = Path(meta["path"])
    assert p.exists() and p.read_text(encoding="utf-8").count("正文内容") == 1
    assert p.read_text(encoding="utf-8").startswith("期末大报告")


def test_md_generation(tmp_path: Path) -> None:
    meta = asyncio.run(
        create_submission_file(
            fmt="md",
            filename="",
            title="课程作业",
            content="正文段落",
            profile=_profile(),
            out_dir=tmp_path,
        )
    )
    assert meta["filename"].endswith(".md")
    txt = Path(meta["path"]).read_text(encoding="utf-8")
    assert txt.startswith("# 课程作业")
    assert "正文段落" in txt


def test_docx_generation(tmp_path: Path) -> None:
    import docx

    out = tmp_path / "report.docx"
    build_docx_document("标题", "正文第一段\n\n- 列表项", out, _profile())
    d = docx.Document(str(out))
    all_text = "\n".join(p.text for p in d.paragraphs)
    assert "测试学生" in all_text and "202600000001" in all_text
    assert "正文第一段" in all_text


@pytest.mark.skipif(_find_browser() is None, reason="No Edge/Chrome browser available")
def test_pdf_generation_real_browser(tmp_path: Path) -> None:
    from pypdf import PdfReader

    meta = asyncio.run(
        create_submission_file(
            fmt="pdf",
            filename="姓名+学号",
            title="期末大报告",
            content="# 自我成长报告\n\n这是 **AI 生成的** 正文内容。\n\n## 总结\n\n谢谢。",
            profile=_profile(),
            out_dir=tmp_path,
        )
    )
    assert meta["filename"] == "测试学生202600000001.pdf"
    p = Path(meta["path"])
    assert p.read_bytes()[:5] == b"%PDF-"
    reader = PdfReader(str(p))
    assert len(reader.pages) >= 1
    text = "".join(page.extract_text() or "" for page in reader.pages)
    compact = text.replace(" ", "")
    assert "测试学生" in compact
    assert "自我成长报告" in compact


@pytest.mark.skipif(_find_browser() is None, reason="No Edge/Chrome browser available")
def test_pdf_has_no_punctuation_at_line_start(tmp_path: Path) -> None:
    from pypdf import PdfReader

    content = (
        "在选修这门课之前，\n我对“心理健康”四个字的理解其实很狭窄。\n"
        "我以为它无非就是讲一些情绪调节的小技巧，\n或者告诉我们要“想开一点”“乐观一点”，\n"
        "甚至隐隐觉得这类课程不过是走个形式。\n然而，十七八周的学习下来，\n"
        "我发现自己当初的判断是多么肤浅。\n这门课没有给我灌鸡汤，\n"
        "也没有要求我必须成为一个“积极向上”的人，\n它做的事情更像是在我内心打开了一盏灯——\n"
        "不是那种刺眼的聚光灯，\n而是一盏柔和却持久的小灯。"
    )
    meta = asyncio.run(
        create_submission_file(
            fmt="pdf",
            filename="行文格式测试",
            title="行文格式测试",
            content=content,
            profile=_profile(),
            out_dir=tmp_path,
        )
    )
    reader = PdfReader(meta["path"])
    lines: list[str] = []
    for page in reader.pages:
        lines.extend((page.extract_text() or "").splitlines())
    bad = [
        ln for ln in (x.strip() for x in lines)
        if ln and ln[0] in "。，、；：？！）》」』】”’…—"
    ]
    assert bad == []

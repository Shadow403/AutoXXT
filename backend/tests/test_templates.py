"""作业模板上传：数据库存储、文本抽取、下载与 API 测试。"""
from __future__ import annotations

import io
import uuid
from datetime import datetime
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.storage import assignments_store, sessions_store
from app.main import app
from app.models.schemas import Assignment, Question
from app.services.templates import (
    create_template,
    delete_template,
    get_template,
    list_templates,
    templates_for_script,
    templates_material,
)


def _data(response):
    body = response.json()
    assert body["code"] == 0 and body["messgae"] == "success"
    return body["data"]


def _docx_bytes() -> bytes:
    d = Document()
    d.add_heading("课程论文写作模板", level=1)
    d.add_paragraph("请以PDF形式提交，文件命名为姓名+学号。")
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "章节"
    table.cell(0, 1).text = "要求"
    table.cell(1, 0).text = "引言"
    table.cell(1, 1).text = "写清楚选课前的真实感受"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


async def test_template_docx_roundtrip_and_text_extraction() -> None:
    aid = f"pytest_a_{uuid.uuid4().hex[:8]}"
    content = _docx_bytes()
    data = await create_template(aid, "论文模板.docx", content, "")
    try:
        assert data["filename"] == "论文模板.docx"
        assert data["size"] == len(content)
        assert "课程论文写作模板" in data["extracted_text"]
        assert "以PDF形式提交" in data["extracted_text"]
        assert "写清楚选课前的真实感受" in data["extracted_text"]  # 表格文本也要抽取

        listed = list_templates(aid)
        assert len(listed) == 1
        assert listed[0]["template_id"] == data["template_id"]
        full = get_template(data["template_id"])
        assert full is not None and full["content"] == content
        material = templates_material(listed)
        assert "论文模板.docx" in material
        assert "姓名+学号" in material
    finally:
        assert delete_template(aid, data["template_id"]) is True
        assert list_templates(aid) == []


async def test_list_templates_does_not_load_large_content_blob() -> None:
    """列表接口只查元数据/文本，避免大 PDF 等 BLOB 读入排序引发 SQLite 临时文件错误。"""
    aid = f"pytest_big_{uuid.uuid4().hex[:8]}"
    big = b"\x00" * (2 * 1024 * 1024 + 123)
    data = await create_template(aid, "大资料.bin", big, "application/octet-stream")
    try:
        rows = list_templates(aid)
        assert len(rows) == 1
        assert rows[0]["filename"] == "大资料.bin"
        assert rows[0]["size"] == len(big)
        assert "content" not in rows[0]
        full = get_template(rows[0]["template_id"])
        assert full is not None and len(full["content"]) == len(big)
    finally:
        delete_template(aid, data["template_id"])


def test_templates_material_explains_template_example_reference_priority() -> None:
    rows = [
        {"filename": "报告模板.docx", "role": "template", "extracted_text": "必须包含实验过程与实验总结"},
        {"filename": "优秀示例.docx", "role": "example", "extracted_text": "每一步先文字说明再截图"},
        {"filename": "命令参考.pdf", "role": "reference", "extracted_text": "Shell 变量与引号规则"},
    ]
    material = templates_material(rows)
    # 模板：必须遵循其结构与格式
    assert "报告模板.docx（作为模板）" in material
    assert "必须作为本次作答的结构与格式依据" in material
    assert "必须包含实验过程与实验总结" in material
    # 示例：模仿结构与风格
    assert "优秀示例.docx（作为示例）" in material
    assert "模仿其中的结构、写法、篇幅、语言风格与呈现方式" in material
    # 参考资料：只补充知识，不能覆盖模板/示例
    assert "命令参考.pdf（作为参考资料）" in material
    assert "仅用于补充知识点、事实与引用" in material
    assert "不能改变模板或示例规定的结构" in material or "不要因为参考资料改变模板或示例" in material


def test_templates_for_script_writes_raw_file(tmp_path: Path) -> None:
    rows = templates_for_script(
        [
            {
                "template_id": "t1",
                "filename": "格式模板.docx",
                "content": b"PK-demo-bytes",
                "size": 14,
                "content_type": "application/octet-stream",
                "extracted_text": "要求：以Word形式提交",
            }
        ],
        tmp_path,
    )
    assert len(rows) == 1
    path = Path(rows[0]["path"])
    assert path.exists()
    assert path.read_bytes() == b"PK-demo-bytes"
    assert rows[0]["filename"] == "格式模板.docx"
    assert rows[0]["extracted_text_preview"].startswith("要求")


def test_template_upload_api_list_download_delete() -> None:
    token = f"pytesttoken{uuid.uuid4().hex[:8]}"
    aid = f"pytest_api_{uuid.uuid4().hex[:8]}"
    sessions_store.save(token, {"confirmed": True, "uid": "u1", "nickname": "测试"})
    assignments_store.for_user("u1").save(
        aid,
        Assignment(
            assignment_id=aid,
            course_id="c1",
            title="测试作业",
            questions=[Question(index=1, qtype="short", title="写报告")],
        ).model_dump(mode="json"),
    )
    headers = {"Authorization": f"Bearer {token}"}
    try:
        client = TestClient(app)
        raw = "请以 PDF 形式提交，文件命名为姓名+学号。\n示例：开头写课程感受。".encode("utf-8")
        resp = client.post(
            f"/api/assignments/{aid}/templates",
            headers=headers,
            files={"file": ("要求.txt", raw, "text/plain")},
        )
        assert resp.status_code == 200, resp.text
        data = _data(resp)
        tid = data["template_id"]
        assert data["filename"] == "要求.txt"
        assert "文件命名为姓名+学号" in data["extracted_text"]

        listed = client.get(f"/api/assignments/{aid}/templates", headers=headers)
        assert listed.status_code == 200
        assert len(_data(listed)) == 1

        dl = client.get(
            f"/api/assignments/{aid}/templates/{tid}/download", headers=headers
        )
        assert dl.status_code == 200
        assert dl.content == raw
        assert "attachment" in dl.headers.get("content-disposition", "")

        preview = client.get(
            f"/api/assignments/{aid}/templates/{tid}/preview", headers=headers
        )
        assert preview.status_code == 200
        assert preview.headers["content-type"].startswith("application/pdf")
        assert preview.content.startswith(b"%PDF")
        txt_text = "".join(
            p.extract_text() or "" for p in PdfReader(io.BytesIO(preview.content)).pages
        )
        assert "文件命名为姓名+学号" in txt_text.replace(" ", "")

        deleted = client.delete(
            f"/api/assignments/{aid}/templates/{tid}", headers=headers
        )
        assert deleted.status_code == 200
        assert _data(client.get(f"/api/assignments/{aid}/templates", headers=headers)) == []
    finally:
        sessions_store.delete(token)
        assignments_store.for_user("u1").delete(aid)
        for t in list_templates(aid, uid="u1"):
            delete_template(aid, t["template_id"], uid="u1")


def test_template_preview_docx_endpoint() -> None:
    token = f"pytesttoken{uuid.uuid4().hex[:8]}"
    aid = f"pytest_api_{uuid.uuid4().hex[:8]}"
    sessions_store.save(token, {"confirmed": True, "uid": "u1", "nickname": "测试"})
    assignments_store.for_user("u1").save(
        aid,
        Assignment(assignment_id=aid, course_id="c1", title="模板预览测试").model_dump(mode="json"),
    )
    headers = {"Authorization": f"Bearer {token}"}
    try:
        client = TestClient(app)
        resp = client.post(
            f"/api/assignments/{aid}/templates",
            headers=headers,
            files={
                "file": (
                    "论文模板.docx",
                    _docx_bytes(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert resp.status_code == 200, resp.text
        tid = _data(resp)["template_id"]
        preview = client.get(
            f"/api/assignments/{aid}/templates/{tid}/preview", headers=headers
        )
        assert preview.status_code == 200
        assert preview.headers["content-type"].startswith("application/pdf")
        assert preview.content.startswith(b"%PDF")
        pdf_text = "".join(
            p.extract_text() or "" for p in PdfReader(io.BytesIO(preview.content)).pages
        )
        compact = pdf_text.replace(" ", "")
        assert "课程论文写作模板" in compact
        assert "以PDF形式提交" in compact
        assert "写清楚选课前的真实感受" in compact
        # 未登录不能预览模板
        assert (
            client.get(f"/api/assignments/{aid}/templates/{tid}/preview").status_code == 401
        )
    finally:
        sessions_store.delete(token)
        assignments_store.for_user("u1").delete(aid)
        for t in list_templates(aid, uid="u1"):
            delete_template(aid, t["template_id"], uid="u1")

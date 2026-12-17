"""提交文件在线预览接口测试（PDF/DOCX/TXT/Markdown/不支持格式）。"""
from __future__ import annotations

import uuid
from io import BytesIO
from datetime import datetime

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf import PdfReader

from app.core.storage import reports_store, sessions_store
from app.main import app


def test_submission_file_preview_endpoint(tmp_path) -> None:
    token = f"pytestpreview{uuid.uuid4().hex[:8]}"
    rid = f"pytestreport_{uuid.uuid4().hex[:8]}"
    sessions_store.save(token, {"confirmed": True, "uid": "u1", "nickname": "测试"})

    pdf_path = tmp_path / "report.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with pdf_path.open("wb") as fh:
        writer.write(fh)

    docx_path = tmp_path / "report.docx"
    d = Document()
    d.add_heading("文档预览标题", level=1)
    d.add_paragraph("这是 DOCX 在线预览内容。")
    d.save(str(docx_path))

    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("纯文本预览 <b>需要转义</b>", encoding="utf-8")
    md_path = tmp_path / "notes.md"
    md_path.write_text("# Markdown 标题\n\n正文内容", encoding="utf-8")
    bad_path = tmp_path / "data.bin"
    bad_path.write_bytes(b"\x00\x01\x02")

    now = datetime.now().isoformat()
    files = []
    for idx, (fmt, path, mime) in enumerate(
        [
            ("pdf", pdf_path, "application/pdf"),
            ("docx", docx_path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            ("txt", txt_path, "text/plain; charset=utf-8"),
            ("md", md_path, "text/markdown; charset=utf-8"),
            ("bin", bad_path, "application/octet-stream"),
        ]
    ):
        files.append(
            {
                "format": fmt,
                "filename": path.name,
                "path": str(path),
                "size": path.stat().st_size,
                "mime": mime,
                "title": "预览测试",
                "source": "pytest",
                "tool_call_id": "",
                "created_at": now,
            }
        )
        reports_store.for_user("u1").save(
        rid,
        {
            "report_id": rid,
            "task_id": rid,
            "assignment_id": "a1",
            "assignment_title": "预览测试",
            "course_name": "测试课程",
            "created_at": now,
            "summary": {},
            "answers": [],
            "markdown": "",
            "submission_files": files,
        },
    )
    headers = {"Authorization": f"Bearer {token}"}
    try:
        client = TestClient(app)
        r = client.get(f"/api/reports/{rid}/submission-files/0/preview", headers=headers)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("application/pdf")
        assert "inline" in r.headers.get("content-disposition", "")
        assert r.content.startswith(b"%PDF")

        r = client.get(f"/api/reports/{rid}/submission-files/1/preview", headers=headers)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/pdf")
        assert r.content.startswith(b"%PDF")
        docx_text = "".join(p.extract_text() or "" for p in PdfReader(BytesIO(r.content)).pages)
        assert "文档预览标题" in docx_text.replace(" ", "")
        assert "这是DOCX在线预览内容" in docx_text.replace(" ", "")

        r = client.get(f"/api/reports/{rid}/submission-files/2/preview", headers=headers)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/pdf")
        txt_text = "".join(p.extract_text() or "" for p in PdfReader(BytesIO(r.content)).pages)
        assert "纯文本预览" in txt_text.replace(" ", "")
        assert "<b>需要转义</b>" in txt_text

        r = client.get(f"/api/reports/{rid}/submission-files/3/preview", headers=headers)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/pdf")
        md_text = "".join(p.extract_text() or "" for p in PdfReader(BytesIO(r.content)).pages)
        assert "Markdown标题" in md_text.replace(" ", "")
        assert "正文内容" in md_text.replace(" ", "")

        r = client.get(f"/api/reports/{rid}/submission-files/4/preview", headers=headers)
        assert r.status_code == 415
        assert "暂不支持在线预览" in r.json()["messgae"]

        # 未登录不能预览
        r = client.get(f"/api/reports/{rid}/submission-files/0/preview")
        assert r.status_code == 401
    finally:
        sessions_store.delete(token)
        reports_store.for_user("u1").delete(rid)

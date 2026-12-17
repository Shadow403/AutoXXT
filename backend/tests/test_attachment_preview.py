"""学习通附件在线预览：统一转 PDF、图片内联、下载缓存与错误处理。"""
from __future__ import annotations

import io
import uuid
from datetime import datetime

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.api import attachments as attachments_api
from app.core.storage import sessions_store
from app.main import app


def _docx_bytes() -> bytes:
    doc = Document()
    doc.add_heading("实验九 附件标题", level=1)
    doc.add_paragraph("这是学习通附件的 DOCX 预览内容。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class FakeAttachmentClient:
    def __init__(self, files):
        self.files = files
        self.calls: dict[str, int] = {}

    async def download_attachment(self, objectid: str):
        self.calls[objectid] = self.calls.get(objectid, 0) + 1
        return self.files[objectid]


def test_attachment_preview_and_cache(tmp_path, monkeypatch) -> None:
    token = f"pytestattach{uuid.uuid4().hex[:8]}"
    sessions_store.save(token, {"confirmed": True, "uid": "u1", "nickname": "测试"})
    pdf_bytes = b"%PDF-1.4\n% fake pdf for preview test\n"
    files = {
        "oid_pdf": {"filename": "实验要求.pdf", "content": pdf_bytes},
        "oid_docx": {"filename": "实验九.docx", "content": _docx_bytes()},
        "oid_png": {"filename": "实验截图.png", "content": b"\x89PNG\r\n\x1a\nfake"},
        "oid_bin": {"filename": "数据.bin", "content": b"\x00\x01\x02"},
    }
    fake = FakeAttachmentClient(files)
    cache_dir = tmp_path / "attachment_cache"

    def _cache_dir():
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    monkeypatch.setattr(attachments_api, "build_client", lambda data: fake)
    monkeypatch.setattr(attachments_api, "_attachment_cache_dir", _cache_dir)
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)
    try:
        # 原生 PDF：直接内联返回 PDF 字节
        r = client.get("/api/attachments/oid_pdf/preview", headers=headers)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("application/pdf")
        assert "inline" in r.headers.get("content-disposition", "")
        assert r.content == pdf_bytes

        # DOCX：转换为可复制文字的 PDF 预览
        r = client.get("/api/attachments/oid_docx/preview", headers=headers)
        assert r.status_code == 200, r.text
        assert r.content.startswith(b"%PDF")
        text = "".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r.content)).pages)
        assert "实验九附件标题" in text.replace(" ", "")
        assert "这是学习通附件的DOCX预览内容" in text.replace(" ", "")

        # 第二次预览使用本地附件缓存与 PDF 内容缓存，不重复请求远端
        r2 = client.get("/api/attachments/oid_docx/preview", headers=headers)
        assert r2.status_code == 200
        assert fake.calls["oid_docx"] == 1

        # 图片：按原始图片内联返回
        r = client.get("/api/attachments/oid_png/preview", headers=headers)
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("image/png")
        assert r.content.startswith(b"\x89PNG")

        # 不支持的格式：415 并给出可读提示
        r = client.get("/api/attachments/oid_bin/preview", headers=headers)
        assert r.status_code == 415
        assert "暂不支持在线预览" in r.json()["messgae"]

        # 缺失文件名时可由前端文件名提示补全扩展名
        files["oid_noext"] = {"filename": "blob", "content": _docx_bytes()}
        r = client.get(
            "/api/attachments/oid_noext/preview",
            params={"filename": "带扩展名的附件.docx"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("application/pdf")

        # 下载同样可复用附件缓存（第三方下载请求不重复拉远端）
        r = client.get("/api/attachments/oid_pdf/download", headers=headers)
        assert r.status_code == 200
        assert r.content == pdf_bytes
        assert "attachment" in r.headers.get("content-disposition", "")
        assert fake.calls["oid_pdf"] == 1

        # 未登录不能预览
        r = client.get("/api/attachments/oid_pdf/preview")
        assert r.status_code == 401
    finally:
        sessions_store.delete(token)

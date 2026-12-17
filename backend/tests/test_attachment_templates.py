"""学习通附件加入资料库（模板/示例/参考资料）测试。"""
from __future__ import annotations

import io
import uuid

from docx import Document
from fastapi.testclient import TestClient

from app.api import templates as templates_api
from app.core.storage import assignments_store, sessions_store
from app.main import app
from app.services.templates import delete_template, list_templates, templates_material


def _data(response):
    body = response.json()
    assert body["code"] == 0
    assert body["messgae"] == "success"
    assert "data" in body
    return body["data"]


def _docx_bytes() -> bytes:
    doc = Document()
    doc.add_heading("实验九 参考资料", level=1)
    doc.add_paragraph("资料库用途测试正文。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_attachment_can_be_added_and_role_changed(tmp_path) -> None:
    token = f"pytestflag{uuid.uuid4().hex[:8]}"
    aid = f"pytestflag_a_{uuid.uuid4().hex[:8]}"
    sessions_store.save(token, {"confirmed": True, "uid": "u1", "nickname": "测试"})
    assignments_store.for_user("u1").save(aid, {"assignment_id": aid, "title": "实验九", "course_name": "Linux"})
    docx = _docx_bytes()

    async def fake_fetch(objectid: str, _token: str):
        assert objectid == "oid_docx"
        return {"filename": "linux操作系统-实验九.docx", "content": docx}

    original_fetch = templates_api._fetch_attachment
    templates_api._fetch_attachment = fake_fetch
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)
    try:
        # 1) 附件作为参考资料加入资料库
        r = client.post(
            f"/api/assignments/{aid}/templates/from-attachment",
            json={"objectid": "oid_docx", "filename": "linux操作系统-实验九.docx", "role": "reference"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        tpl = _data(r)
        tid = tpl["template_id"]
        assert tpl["role"] == "reference"
        assert tpl["source_objectid"] == "oid_docx"
        assert tpl["filename"] == "linux操作系统-实验九.docx"
        assert "实验九参考资料" in tpl["extracted_text"].replace(" ", "")

        listed = list_templates(aid, uid="u1")
        assert len(listed) == 1
        assert listed[0]["role"] == "reference"
        material = templates_material(listed)
        assert "（作为参考资料）" in material
        assert "资料库用途测试正文" in material

        # 2) 同一附件再次导入只更新用途，不重复保存
        r = client.post(
            f"/api/assignments/{aid}/templates/from-attachment",
            json={"objectid": "oid_docx", "filename": "linux操作系统-实验九.docx", "role": "example"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert _data(r)["template_id"] == tid
        assert _data(r)["role"] == "example"
        listed = list_templates(aid, uid="u1")
        assert len(listed) == 1
        assert listed[0]["template_id"] == tid
        assert listed[0]["role"] == "example"
        assert "（作为示例）" in templates_material(listed)

        # 3) 改为模板
        r = client.post(
            f"/api/assignments/{aid}/templates/from-attachment",
            json={"objectid": "oid_docx", "role": "template"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert _data(r)["role"] == "template"
        assert "（作为模板）" in templates_material(list_templates(aid, uid="u1"))

        # 4) 非法用途与不存在的作业
        r = client.post(
            f"/api/assignments/{aid}/templates/from-attachment",
            json={"objectid": "oid_docx", "role": "unknown"},
            headers=headers,
        )
        assert r.status_code == 400
        r = client.post(
            "/api/assignments/not_exists/templates/from-attachment",
            json={"objectid": "oid_docx", "role": "reference"},
            headers=headers,
        )
        assert r.status_code == 404

        # 5) 删除资料后列表为空；未登录不可操作
        assert client.delete(f"/api/assignments/{aid}/templates/{tid}", headers=headers).status_code == 200
        assert list_templates(aid, uid="u1") == []
        assert client.post(
            f"/api/assignments/{aid}/templates/from-attachment",
            json={"objectid": "oid_docx", "role": "reference"},
        ).status_code == 401
    finally:
        templates_api._fetch_attachment = original_fetch
        for row in list_templates(aid, uid="u1"):
            delete_template(aid, row["template_id"], uid="u1")
        sessions_store.delete(token)
        assignments_store.for_user("u1").delete(aid)


def test_uploaded_template_role_can_be_changed_after_upload() -> None:
    token = f"pytestrole{uuid.uuid4().hex[:8]}"
    aid = f"pytestrole_a_{uuid.uuid4().hex[:8]}"
    sessions_store.save(token, {"confirmed": True, "uid": "u1", "nickname": "测试"})
    assignments_store.for_user("u1").save(aid, {"assignment_id": aid, "title": "实验十", "course_name": "Linux"})
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app)
    try:
        # 上传默认作为模板
        r = client.post(
            f"/api/assignments/{aid}/templates",
            files={"file": ("上传资料.txt", "模板上传测试内容".encode("utf-8"), "text/plain")},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        tid = _data(r)["template_id"]
        assert _data(r)["role"] == "template"

        # 上传后改为示例
        r = client.patch(
            f"/api/assignments/{aid}/templates/{tid}",
            json={"role": "example"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert _data(r)["role"] == "example"
        assert _data(r)["template_id"] == tid
        listed = list_templates(aid, uid="u1")
        assert listed[0]["role"] == "example"
        assert "（作为示例）" in templates_material(listed)

        # 再改为参考资料
        r = client.patch(
            f"/api/assignments/{aid}/templates/{tid}",
            json={"role": "reference"},
            headers=headers,
        )
        assert r.status_code == 200
        assert _data(r)["role"] == "reference"
        assert "（作为参考资料）" in templates_material(list_templates(aid, uid="u1"))

        # 非法用途 / 不存在 / 未登录
        assert client.patch(
            f"/api/assignments/{aid}/templates/{tid}", json={"role": "bad"}, headers=headers
        ).status_code == 400
        assert client.patch(
            f"/api/assignments/{aid}/templates/not_exist", json={"role": "example"}, headers=headers
        ).status_code == 404
        assert client.patch(
            f"/api/assignments/{aid}/templates/{tid}", json={"role": "example"}
        ).status_code == 401
    finally:
        for row in list_templates(aid, uid="u1"):
            delete_template(aid, row["template_id"], uid="u1")
        sessions_store.delete(token)
        assignments_store.for_user("u1").delete(aid)

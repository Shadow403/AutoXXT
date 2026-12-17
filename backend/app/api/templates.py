"""作业模板上传接口：AI 代写前上传示例/要求模板，供 AI 判断与参考。"""
from __future__ import annotations

import mimetypes
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile

from app.api.attachments import _fetch_attachment
from app.api.deps import require_confirmed
from app.core.settings import get_settings
from app.core.storage import assignments_store, normalize_owner_uid
from app.models.schemas import AttachmentToTemplateRequest, TemplateInfo, TemplateRoleUpdate
from app.services.preview_files import (
    UnsupportedPreviewError,
    render_preview_pdf_from_bytes,
)
from app.services.session import session_manager
from app.services.templates import (
    create_or_update_attachment_template,
    create_template,
    delete_template,
    get_template,
    list_templates,
    normalize_template_role,
    update_template_role,
)

router = APIRouter()


def _uid(token: str) -> str:
    data = session_manager.get(token) or {}
    return normalize_owner_uid(data.get("uid") or token)


@router.get("/{assignment_id}/templates", response_model=list[TemplateInfo])
async def list_assignment_templates(
    assignment_id: str,
    token: str = Depends(require_confirmed),
) -> list[TemplateInfo]:
    uid = _uid(token)
    return [TemplateInfo(**t) for t in list_templates(assignment_id, uid=uid)]


@router.post("/{assignment_id}/templates", response_model=TemplateInfo)
async def upload_assignment_template(
    assignment_id: str,
    file: UploadFile = File(...),
    role: str = Form("template"),
    token: str = Depends(require_confirmed),
) -> TemplateInfo:
    uid = _uid(token)
    if assignments_store.for_user(uid).load(assignment_id) is None:
        raise HTTPException(status_code=404, detail="作业不存在，请先刷新作业列表")
    settings = get_settings()
    max_bytes = max(1, int(settings.template_max_size_mb)) * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"资料文件过大（上限 {settings.template_max_size_mb} MB）",
        )
    try:
        normalized_role = normalize_template_role(role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        data = await create_template(
            assignment_id,
            file.filename or "template.bin",
            content,
            file.content_type or "",
            role=normalized_role,
            uid=uid,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return TemplateInfo(**data)


@router.post("/{assignment_id}/templates/from-attachment", response_model=TemplateInfo)
async def add_attachment_to_templates(
    assignment_id: str,
    req: AttachmentToTemplateRequest,
    token: str = Depends(require_confirmed),
) -> TemplateInfo:
    """把学习通附件加入资料库，可选择用途：模板 / 示例 / 参考资料。"""
    uid = _uid(token)
    if assignments_store.for_user(uid).load(assignment_id) is None:
        raise HTTPException(status_code=404, detail="作业不存在，请先刷新作业列表")
    objectid = str(req.objectid or "").strip()
    if not objectid:
        raise HTTPException(status_code=400, detail="缺少附件 objectid")
    try:
        role = normalize_template_role(req.role)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    fetched = await _fetch_attachment(objectid, token)
    content = fetched.get("content") or b""
    if not content:
        raise HTTPException(status_code=404, detail="无法获取附件内容")
    settings = get_settings()
    max_bytes = max(1, int(settings.template_max_size_mb)) * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"附件过大，无法作为资料保存（上限 {settings.template_max_size_mb} MB）",
        )
    filename = str(fetched.get("filename") or req.filename or f"{objectid}.bin")
    if req.filename and not Path(filename).suffix:
        filename = Path(req.filename).name
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    data = await create_or_update_attachment_template(
        assignment_id,
        objectid,
        filename,
        content,
        content_type,
        role,
        uid=uid,
    )
    return TemplateInfo(**data)


@router.patch("/{assignment_id}/templates/{template_id}", response_model=TemplateInfo)
async def update_assignment_template_role(
    assignment_id: str,
    template_id: str,
    req: TemplateRoleUpdate,
    token: str = Depends(require_confirmed),
) -> TemplateInfo:
    """修改已上传/已导入资料的用途：模板 / 示例 / 参考资料。"""
    uid = _uid(token)
    data = get_template(template_id, uid=uid)
    if data is None or data.get("assignment_id") != assignment_id:
        raise HTTPException(status_code=404, detail="资料不存在")
    try:
        updated = update_template_role(template_id, req.role, uid=uid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    return TemplateInfo(**updated)


@router.get("/{assignment_id}/templates/{template_id}/download")
async def download_assignment_template(
    assignment_id: str,
    template_id: str,
    token: str = Depends(require_confirmed),
) -> Response:
    uid = _uid(token)
    data = get_template(template_id, uid=uid)
    if data is None or data.get("assignment_id") != assignment_id:
        raise HTTPException(status_code=404, detail="模板不存在")
    filename = data.get("filename") or "template.bin"
    disposition = f"attachment; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=data.get("content") or b"",
        media_type=data.get("content_type") or "application/octet-stream",
        headers={"Content-Disposition": disposition},
    )


@router.get("/{assignment_id}/templates/{template_id}/preview")
async def preview_assignment_template(
    assignment_id: str,
    template_id: str,
    token: str = Depends(require_confirmed),
):
    """在线预览上传的资料（模板/示例/参考资料，与提交文件统一为 PDF 预览 / 图片预览）。"""
    uid = _uid(token)
    data = get_template(template_id, uid=uid)
    if data is None or data.get("assignment_id") != assignment_id:
        raise HTTPException(status_code=404, detail="模板不存在")
    content = data.get("content") or b""
    filename = data.get("filename") or "template.bin"
    suffix = Path(filename).suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}:
        media = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return Response(
            content=content,
            media_type=media,
            headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(filename)}",
                "Cache-Control": "no-store",
            },
        )
    try:
        pdf_bytes = render_preview_pdf_from_bytes(content, filename)
    except UnsupportedPreviewError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"模板预览转换失败：{exc}") from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(Path(filename).stem + '.pdf')}",
            "Cache-Control": "no-store",
        },
    )


@router.delete("/{assignment_id}/templates/{template_id}")
async def delete_assignment_template(
    assignment_id: str,
    template_id: str,
    token: str = Depends(require_confirmed),
) -> dict[str, bool]:
    uid = _uid(token)
    if not delete_template(assignment_id, template_id, uid=uid):
        raise HTTPException(status_code=404, detail="模板不存在")
    return {"ok": True}

"""报告接口：报告列表 / 详情 / Markdown 导出 / docx 下载 / 在线预览。"""
from __future__ import annotations

import mimetypes
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response

from app.api.deps import require_confirmed
from app.core.storage import normalize_owner_uid, reports_store
from app.models.schemas import (
    Question,
    ReportDetail,
    ReportMeta,
    SubmissionFile,
)
from app.services.docx_preview import docx_to_html
from app.services.preview_files import (
    UnsupportedPreviewError,
    render_preview_pdf_from_path,
)
from app.services.session import session_manager
from app.services.text_normalize import normalize_data, normalize_text

router = APIRouter()


def _uid(token: str) -> str:
    return normalize_owner_uid(session_manager.user_uid(token) or token)


@router.get("", response_model=list[ReportMeta])
async def list_reports(token: str = Depends(require_confirmed)) -> list[ReportMeta]:
    store = reports_store.for_user(_uid(token))
    metas: list[ReportMeta] = []
    for key in store.keys():
        data = store.load(key)
        if not data:
            continue
        data = normalize_data(data)
        summary = data.get("summary", {})
        metas.append(
            ReportMeta(
                report_id=data.get("report_id", key),
                task_id=data.get("task_id", ""),
                assignment_id=data.get("assignment_id", ""),
                assignment_title=data.get("assignment_title", ""),
                course_name=data.get("course_name", ""),
                created_at=datetime.fromisoformat(data["created_at"]),
                score=summary.get("score"),
                total=summary.get("total"),
                docx_path=data.get("docx_path", ""),
                submission_formats=[
                    f.get("format", "") for f in data.get("submission_files", []) if f.get("format")
                ],
            )
        )
    metas.sort(key=lambda m: m.created_at, reverse=True)
    return metas


@router.get("/{report_id}", response_model=ReportDetail)
async def get_report(report_id: str, token: str = Depends(require_confirmed)) -> ReportDetail:
    data = reports_store.for_user(_uid(token)).load(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="报告不存在")
    data = normalize_data(data)
    return ReportDetail(
        report_id=data.get("report_id", report_id),
        task_id=data.get("task_id", ""),
        assignment_id=data.get("assignment_id", ""),
        assignment_title=data.get("assignment_title", ""),
        course_name=data.get("course_name", ""),
        created_at=datetime.fromisoformat(data["created_at"]),
        summary=data.get("summary", {}),
        answers=[Question(**q) for q in data.get("answers", [])],
        markdown=data.get("markdown", ""),
        docx_path=data.get("docx_path", ""),
        source_docx_path=data.get("source_docx_path", ""),
        submission_requirement=data.get("submission_requirement", ""),
        submission_files=[SubmissionFile(**f) for f in data.get("submission_files", [])],
    )


@router.get("/{report_id}/markdown", response_class=PlainTextResponse)
async def export_markdown(report_id: str, token: str = Depends(require_confirmed)) -> str:
    data = reports_store.for_user(_uid(token)).load(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="报告不存在")
    return normalize_text(data.get("markdown", ""))


@router.get("/{report_id}/docx")
async def export_docx(report_id: str, token: str = Depends(require_confirmed)) -> FileResponse:
    data = reports_store.for_user(_uid(token)).load(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="报告不存在")
    docx_path = data.get("docx_path", "")
    if not docx_path or not Path(docx_path).exists():
        raise HTTPException(status_code=404, detail="该报告未生成 docx 文件")
    return FileResponse(docx_path, filename=Path(docx_path).name)


@router.get("/{report_id}/submission-files/{index}/download")
async def download_submission_file(
    report_id: str,
    index: int,
    token: str = Depends(require_confirmed),
) -> FileResponse:
    """下载 AI 按提交形式要求生成的 PDF/DOCX 等交付文件。"""
    data = reports_store.for_user(_uid(token)).load(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="报告不存在")
    files = data.get("submission_files", [])
    if index < 0 or index >= len(files):
        raise HTTPException(status_code=404, detail="提交文件不存在")
    item = files[index]
    file_path = item.get("path", "")
    if not file_path or not Path(file_path).exists():
        raise HTTPException(status_code=404, detail="提交文件已不存在")
    return FileResponse(
        file_path,
        filename=item.get("filename") or Path(file_path).name,
        media_type=item.get("mime") or None,
    )


@router.get("/{report_id}/submission-files/{index}/preview")
async def preview_submission_file(
    report_id: str,
    index: int,
    token: str = Depends(require_confirmed),
):
    """在线预览 AI 生成的提交文件。

    文档文件（PDF/DOCX/TXT/MD/CSV/JSON/HTML/XLSX/PPTX）统一转换为 PDF（或原样 PDF）
    返回，前端用同一个 PDF 阅读器展示；图片返回 inline 图片；不支持格式返回 415。
    """
    data = reports_store.for_user(_uid(token)).load(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="报告不存在")
    files = data.get("submission_files", [])
    if index < 0 or index >= len(files):
        raise HTTPException(status_code=404, detail="提交文件不存在")
    item = files[index]
    file_path = item.get("path", "")
    path = Path(file_path)
    if not file_path or not path.exists():
        raise HTTPException(status_code=404, detail="提交文件已不存在")
    filename = item.get("filename") or path.name
    suffix = path.suffix.lower()

    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}:
        media = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(
            str(path),
            media_type=media,
            headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(filename)}",
                "Cache-Control": "no-store",
            },
        )
    try:
        pdf_bytes = render_preview_pdf_from_path(path, filename)
    except UnsupportedPreviewError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"预览转换失败：{exc}") from exc
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(Path(filename).stem + '.pdf')}",
            "Cache-Control": "no-store",
        },
    )


@router.get("/{report_id}/preview", response_class=HTMLResponse)
async def preview_docx(
    report_id: str,
    source: int = 0,
    token: str = Depends(require_confirmed),
) -> HTMLResponse:
    """在线预览实验报告 docx（HTML，图片内联 base64，无需下载）。

    ``source=0`` 预览 AI 完成后的文件；``source=1`` 预览原始模板源文件（对比用）。
    """
    data = reports_store.for_user(_uid(token)).load(report_id)
    if not data:
        raise HTTPException(status_code=404, detail="报告不存在")
    docx_path = data.get("source_docx_path", "") if source else data.get("docx_path", "")
    if not docx_path or not Path(docx_path).exists():
        raise HTTPException(status_code=404, detail="该报告未生成 docx 文件")
    try:
        html = docx_to_html(docx_path)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"预览生成失败：{exc}") from exc
    return HTMLResponse(content=html)

"""学习通附件接口：代理下载与统一在线预览。"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.deps import require_confirmed
from app.core.settings import get_settings
from app.services.preview_files import (
    UnsupportedPreviewError,
    render_preview_pdf_from_bytes,
)
from app.services.session import build_client, session_manager

router = APIRouter()

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}


async def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


def _attachment_cache_dir() -> Path:
    settings = get_settings()
    base = Path(settings.data_dir)
    if not base.is_absolute():
        base = (Path.cwd() / base).resolve()
    out = base / "attachment_cache"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _cache_paths(objectid: str) -> tuple[Path, Path]:
    key = hashlib.sha256(objectid.encode("utf-8")).hexdigest()[:40]
    folder = _attachment_cache_dir()
    return folder / f"{key}.bin", folder / f"{key}.json"


def _write_cache_atomic(path: Path, payload: bytes) -> None:
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_bytes(payload)
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


async def _fetch_attachment(objectid: str, token: str) -> dict[str, Any]:
    """下载附件并缓存在本地，后续预览/下载无需重复等待远端。"""
    bin_path, meta_path = _cache_paths(objectid)
    try:
        if bin_path.exists() and bin_path.stat().st_size > 0 and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            content = bin_path.read_bytes()
            if content:
                return {
                    "filename": str(meta.get("filename") or objectid),
                    "content": content,
                }
    except (OSError, ValueError):
        pass

    data = session_manager.get(token) or {}
    client = build_client(data)
    try:
        result = await client.download_attachment(objectid)
    finally:
        await _close(client)

    filename = str(result.get("filename") or f"{objectid}.bin")
    content = result.get("content") or b""
    if content:
        try:
            _write_cache_atomic(bin_path, content)
            _write_cache_atomic(
                meta_path,
                json.dumps({"filename": filename}, ensure_ascii=False).encode("utf-8"),
            )
        except OSError:
            pass
    return {"filename": filename, "content": content}


@router.get("/{objectid}/download")
async def download_attachment(
    objectid: str,
    token: str = Depends(require_confirmed),
) -> Response:
    """代理下载附件。

    cldisk 签名地址绑定请求会话，浏览器直连会被拦截，故由后端代理：
    先换取签名地址，再下载文件字节，最后以附件形式返回给浏览器。
    """
    result = await _fetch_attachment(objectid, token)
    content = result.get("content") or b""
    if not content:
        raise HTTPException(status_code=404, detail="无法获取附件内容")

    filename = result.get("filename") or f"{objectid}.bin"
    # RFC 5987 文件名编码，兼容中文
    disposition = f"attachment; filename*=UTF-8''{quote(filename)}"
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": disposition},
    )


@router.get("/{objectid}/preview")
async def preview_attachment(
    objectid: str,
    filename: str | None = None,
    token: str = Depends(require_confirmed),
) -> Response:
    """在线预览学习通附件：图片内联返回，其它文档统一转换为 PDF。"""
    result = await _fetch_attachment(objectid, token)
    content = result.get("content") or b""
    if not content:
        raise HTTPException(status_code=404, detail="无法获取附件内容")

    display_name = str(result.get("filename") or objectid)
    hint = Path(filename or "").name
    if hint and not Path(display_name).suffix and Path(hint).suffix:
        display_name = hint
    suffix = Path(display_name).suffix.lower()

    if suffix in _IMAGE_SUFFIXES:
        media = mimetypes.guess_type(display_name)[0] or "application/octet-stream"
        return Response(
            content=content,
            media_type=media,
            headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(display_name)}",
                "Cache-Control": "no-store",
            },
        )

    try:
        pdf_bytes = render_preview_pdf_from_bytes(content, display_name)
    except UnsupportedPreviewError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"附件预览转换失败：{exc}") from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f"inline; filename*=UTF-8''{quote(Path(display_name).stem + '.pdf')}"
            ),
            "Cache-Control": "no-store",
        },
    )

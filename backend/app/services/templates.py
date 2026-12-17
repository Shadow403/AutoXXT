"""作业资料存储（数据库）：模板、示例、要求或引用的参考资料均统一归档于此。

资料原文件字节、抽取出的文本、文件元信息全部保存在 ``autoxxt_templates`` 表；
不依赖磁盘文件，可随 SQLite / MySQL / PostgreSQL 一起迁移。
"""
from __future__ import annotations

import mimetypes
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import defer

from app.core.database import TemplateBlob, get_session, with_db_retry
from app.core.settings import get_settings
from app.core.storage import LEGACY_UID, normalize_owner_uid
from app.services.notice_processor import extract_text_from_bytes
from app.utils.logger import logger

MAX_TEXT_PER_TEMPLATE = 50000
MAX_TOTAL_TEMPLATE_TEXT = 100000
TEMPLATE_ROLES = {
    "template": "模板",
    "example": "示例",
    "reference": "参考资料",
}


def normalize_template_role(role: str | None) -> str:
    value = str(role or "").strip().lower()
    aliases = {
        "模板": "template",
        "示例": "example",
        "样例": "example",
        "参考资料": "reference",
        "参考": "reference",
        "reference_material": "reference",
    }
    value = aliases.get(value, value)
    if not value:
        value = "template"
    if value not in TEMPLATE_ROLES:
        raise ValueError("资料用途仅支持 template（模板）/ example（示例）/ reference（参考资料）")
    return value


def _clean_filename(filename: str) -> str:
    name = Path(str(filename or "").replace("\\", "/")).name.strip()
    name = name.replace("\x00", "")
    return name[:240] or "template.bin"


def _to_dict(row: TemplateBlob, *, text_limit: int | None = None) -> dict[str, Any]:
    text = row.extracted_text or ""
    if text_limit is not None and len(text) > text_limit:
        text = text[:text_limit] + "\n…（模板抽取文本较长，已截断显示）"
    return {
        "template_id": row.template_id,
        "assignment_id": row.assignment_id,
        "filename": row.filename,
        "content_type": row.content_type or "application/octet-stream",
        "size": int(row.size or 0),
        "extracted_text": text,
        "role": getattr(row, "role", None) or "template",
        "source_objectid": getattr(row, "source_objectid", None) or "",
        "created_at": row.created_at,
    }


async def create_template(
    assignment_id: str,
    filename: str,
    content: bytes,
    content_type: str = "",
    role: str = "template",
    source_objectid: str = "",
    uid: str = LEGACY_UID,
) -> dict[str, Any]:
    """保存上传的模板文件并抽取文本；返回元数据字典。"""
    if not content:
        raise ValueError("上传的文件为空")
    settings = get_settings()
    max_bytes = max(1, int(settings.template_max_size_mb)) * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"资料文件过大（上限 {settings.template_max_size_mb} MB）")
    clean_name = _clean_filename(filename)
    normalized_role = normalize_template_role(role)
    ctype = content_type or mimetypes.guess_type(clean_name)[0] or "application/octet-stream"
    extracted = await_extract_text(clean_name, content)
    if len(extracted) > MAX_TEXT_PER_TEMPLATE:
        extracted = extracted[:MAX_TEXT_PER_TEMPLATE] + "\n…（模板文本已截断）"
    template_id = uuid.uuid4().hex
    row = TemplateBlob(
        template_id=template_id,
        owner_uid=normalize_owner_uid(uid),
        assignment_id=assignment_id,
        filename=clean_name,
        content_type=ctype,
        size=len(content),
        content=content,
        extracted_text=extracted,
        role=normalized_role,
        source_objectid=str(source_objectid or ""),
        created_at=datetime.now(),
    )

    def _do_save() -> None:
        with get_session() as session:
            session.add(row)
            session.commit()

    with_db_retry(_do_save)
    return _to_dict(row)


def find_template_by_source(
    assignment_id: str, objectid: str, *, uid: str = LEGACY_UID
) -> dict[str, Any] | None:
    """按来源附件 objectid 查找已导入的资料（不含完整 content）。"""
    if not objectid:
        return None

    def _do_find() -> TemplateBlob | None:
        with get_session() as session:
            return session.scalar(
                select(TemplateBlob).where(
                    TemplateBlob.owner_uid == normalize_owner_uid(uid),
                    TemplateBlob.assignment_id == assignment_id,
                    TemplateBlob.source_objectid == objectid,
                )
            )

    row = with_db_retry(_do_find)
    return _to_dict(row) if row is not None else None


def update_template_role(
    template_id: str, role: str, *, uid: str = LEGACY_UID
) -> dict[str, Any] | None:
    normalized_role = normalize_template_role(role)

    def _do_update() -> dict[str, Any] | None:
        with get_session() as session:
            row = session.get(TemplateBlob, template_id)
            if row is None or row.owner_uid != normalize_owner_uid(uid):
                return None
            row.role = normalized_role
            session.commit()
            return _to_dict(row)

    return with_db_retry(_do_update)


async def create_or_update_attachment_template(
    assignment_id: str,
    objectid: str,
    filename: str,
    content: bytes,
    content_type: str = "",
    role: str = "reference",
    uid: str = LEGACY_UID,
) -> dict[str, Any]:
    """把学习通附件加入资料库：已导入过则只更新用途，不重复保存文件。"""
    normalized_role = normalize_template_role(role)
    existing = find_template_by_source(assignment_id, objectid, uid=uid)
    if existing is not None:
        updated = update_template_role(existing["template_id"], normalized_role, uid=uid)
        if updated is not None:
            return updated
    return await create_template(
        assignment_id,
        filename,
        content,
        content_type,
        role=normalized_role,
        source_objectid=objectid,
        uid=uid,
    )


def await_extract_text(filename: str, content: bytes) -> str:
    """抽取模板文本（同步、尽力而为）；支持 docx/pdf/txt/md/csv/json/xlsx/pptx。"""
    try:
        text = extract_text_from_bytes(filename, content)
    except Exception as exc:  # noqa: BLE001
        logger.warning("模板 {} 文本抽取失败：{}", filename, exc)
        text = f"[模板 {filename} 文本抽取失败：{exc}]"
    return text or ""


def list_templates(
    assignment_id: str, *, text_limit: int | None = 4000, uid: str = LEGACY_UID
) -> list[dict[str, Any]]:
    def _do_list() -> list[dict[str, Any]]:
        with get_session() as session:
            rows = list(
                session.scalars(
                    select(TemplateBlob)
                    # 列表只需要元数据/抽取文本，绝不加载 content 大字段：
                    # 避免大 PDF/DOCX 触发 SQLite 临时排序文件，也减少内存占用
                    .options(defer(TemplateBlob.content))
                    .where(
                        TemplateBlob.owner_uid == normalize_owner_uid(uid),
                        TemplateBlob.assignment_id == assignment_id,
                    )
                    .order_by(TemplateBlob.created_at)
                ).all()
            )
            return [_to_dict(row, text_limit=text_limit) for row in rows]

    return list(with_db_retry(_do_list) or [])


def get_template(template_id: str, *, uid: str = LEGACY_UID) -> dict[str, Any] | None:
    """获取模板（含完整字节内容；不要直接返回给前端 JSON）。"""
    def _do_get() -> dict[str, Any] | None:
        with get_session() as session:
            row = session.get(TemplateBlob, template_id)
            if row is None or row.owner_uid != normalize_owner_uid(uid):
                return None
            data = _to_dict(row)
            data["content"] = bytes(row.content or b"")
            return data

    return with_db_retry(_do_get)


def delete_template(
    assignment_id: str, template_id: str, *, uid: str = LEGACY_UID
) -> bool:
    def _do_delete() -> bool:
        with get_session() as session:
            row = session.get(TemplateBlob, template_id)
            if (
                row is None
                or row.assignment_id != assignment_id
                or row.owner_uid != normalize_owner_uid(uid)
            ):
                return False
            session.delete(row)
            session.commit()
            return True

    return bool(with_db_retry(_do_delete))


def templates_material(templates: list[dict[str, Any]]) -> str:
    """把模板抽取文本整理为给 AI 的参考材料（带文件名和截断保护）。"""
    role_instructions = {
        "template": "必须作为本次作答的结构与格式依据：严格遵循其中的章节、字段、顺序、步骤、版式与命名等规定，不得擅自增删、拆分或替换。",
        "example": "请作为本次作答的范例：模仿其中的结构、写法、篇幅、语言风格与呈现方式。",
        "reference": "仅用于补充知识点、事实与引用；不要因为参考资料改变模板或示例规定的结构、格式与步骤。",
    }
    parts: list[str] = []
    used = 0
    for t in templates:
        text = str(t.get("extracted_text") or "").strip()
        if not text:
            continue
        name = t.get("filename") or "模板"
        role = str(t.get("role") or "template")
        if role not in TEMPLATE_ROLES:
            role = "template"
        role_label = TEMPLATE_ROLES[role]
        remaining = MAX_TOTAL_TEMPLATE_TEXT - used
        if remaining <= 0:
            break
        instruction = role_instructions[role]
        prefix = f"【学生上传的参考资料：{name}（作为{role_label}）】\n【用途要求：{instruction}】\n"
        piece = text[: max(0, remaining - len(prefix))]
        if not piece:
            continue
        used += len(piece)
        parts.append(prefix + piece)
    return "\n\n".join(parts)


def templates_for_script(templates: list[dict[str, Any]], context_dir: Path) -> list[dict[str, Any]]:
    """在任务上下文目录写出模板副本，供 AI 脚本读取原始文件（如按 docx 模板排版）。

    返回去掉完整 extracted_text 的元数据（含 path），避免 assignment.json 过大。
    """
    out_dir = context_dir / "templates"
    out_dir.mkdir(parents=True, exist_ok=True)
    result: list[dict[str, Any]] = []
    for idx, t in enumerate(templates, 1):
        safe_name = _clean_filename(t.get("filename") or f"template_{idx}")
        dest = out_dir / f"{idx}_{safe_name}"
        content = t.get("content")
        if content is not None:
            dest.write_bytes(bytes(content))
        result.append(
            {
                "template_id": t.get("template_id", ""),
                "filename": t.get("filename", ""),
                "content_type": t.get("content_type", ""),
                "size": t.get("size", 0),
                "role": t.get("role", "template"),
                "source_objectid": t.get("source_objectid", ""),
                "path": str(dest.resolve()),
                "extracted_text_preview": str(t.get("extracted_text") or "")[:1200],
            }
        )
    return result

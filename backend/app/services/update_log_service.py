"""更新日志服务：按角色返回可见条目，管理员专属内容不会下发给普通用户。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.version import get_version
from app.utils.logger import logger

UPDATE_LOG_FILE = Path(__file__).resolve().parent.parent / "content" / "update_log.json"


def _load_entries() -> list[dict[str, Any]]:
    try:
        data = json.loads(UPDATE_LOG_FILE.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("读取更新日志失败：{}", exc)
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


def get_update_log(is_admin: bool = False) -> dict[str, Any]:
    """汇总更新日志；普通用户不会收到 admin_only 的条目或条目片段。"""
    entries: list[dict[str, Any]] = []
    for raw in _load_entries():
        entry_admin_only = bool(raw.get("admin_only"))
        if entry_admin_only and not is_admin:
            continue
        raw_items = raw.get("items") if isinstance(raw.get("items"), list) else []
        update_count = len(raw_items)
        visible_items: list[dict[str, Any]] = []
        for item in raw_items:
            if isinstance(item, str):
                item = {"text": item}
            if not isinstance(item, dict):
                continue
            item_admin_only = bool(item.get("admin_only"))
            if item_admin_only and not is_admin:
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            visible_items.append(
                {
                    "text": text,
                    "admin_only": item_admin_only,
                    "icon": str(item.get("icon") or ""),
                    "type": str(item.get("type") or ""),
                    "type_label": str(item.get("type_label") or ""),
                    "scope": str(item.get("scope") or ""),
                    "hash": str(item.get("hash") or ""),
                }
            )
        if not visible_items:
            continue
        entries.append(
            {
                "id": str(raw.get("id") or ""),
                "version": str(raw.get("version") or ""),
                "date": str(raw.get("date") or ""),
                "title": str(raw.get("title") or "更新内容"),
                "summary": str(raw.get("summary") or ""),
                "admin_only": entry_admin_only,
                "update_count": update_count,
                "items": visible_items,
            }
        )
    return {
        "entries": entries,
        "count": len(entries),
        "is_admin": bool(is_admin),
        "version": get_version(),
    }

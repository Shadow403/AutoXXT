"""课程接口。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import require_confirmed
from app.models.schemas import Course
from app.services.session import build_client, session_manager

router = APIRouter()


async def _close(client: Any) -> None:
    close = getattr(client, "close", None)
    if callable(close):
        await close()


@router.get("", response_model=list[Course])
async def list_courses(token: str = Depends(require_confirmed)) -> list[Course]:
    data = session_manager.get(token) or {}
    client = build_client(data)
    try:
        return await client.list_courses()
    finally:
        await _close(client)

"""更新日志接口（开源版仅返回公开更新记录）。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app.api.deps import require_confirmed
from app.services import update_log_service

router = APIRouter()


@router.get("")
async def get_updates(token: str = Depends(require_confirmed)) -> dict[str, Any]:
    return update_log_service.get_update_log(is_admin=False)

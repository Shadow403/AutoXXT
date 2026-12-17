"""AI Token 用量统计接口（按当前学习通账号隔离）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_confirmed
from app.core.storage import normalize_owner_uid
from app.models.schemas import TokenUsageSummary
from app.services.session import session_manager
from app.services.token_usage import summarize_token_usage

router = APIRouter()


@router.get("/summary", response_model=TokenUsageSummary)
async def get_usage_summary(token: str = Depends(require_confirmed)) -> TokenUsageSummary:
    uid = normalize_owner_uid(session_manager.user_uid(token) or token)
    return TokenUsageSummary(**summarize_token_usage(uid))

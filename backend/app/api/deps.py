"""API 依赖：会话 token 校验。"""
from __future__ import annotations

from fastapi import Depends, HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.services.session import session_manager


bearer_auth = HTTPBearer(
    scheme_name="BearerAuth",
    bearerFormat="Session Token",
    description=(
        "统一登录鉴权：点击页面右上角 Authorize，填入登录接口返回的 data.token 即可；"
        "Swagger 会自动在请求头带上 Authorization: Bearer 前缀。"
    ),
    auto_error=False,
)


async def get_session_token(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_auth),
) -> str:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="未登录")
    token = credentials.credentials.strip()
    if not token:
        raise HTTPException(status_code=401, detail="未登录")
    if not session_manager.get(token):
        raise HTTPException(status_code=401, detail="会话不存在或已过期")
    return token


async def require_confirmed(
    token: str = Depends(get_session_token),
) -> str:
    if not session_manager.is_confirmed(token):
        raise HTTPException(status_code=401, detail="登录未确认")
    return token

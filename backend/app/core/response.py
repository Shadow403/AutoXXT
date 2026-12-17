"""统一 JSON 响应外层格式。

与 ``backend/tests/default.json`` 保持一致：
    {"code": 0, "messgae": "success", "data": ...}
说明：字段名 ``messgae`` 是题目给定的 default.json 原样拼写，不是笔误。

所有业务 JSON 响应（成功、失败）都由 ApiEnvelopeMiddleware 包成这一层；
文件下载、图片、PDF 预览、HTML、SSE 等非 JSON 响应保持二进制/文本原样。
"""
from __future__ import annotations

import json
from typing import Any

from fastapi.responses import JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

SUCCESS_CODE = 0
SUCCESS_MESSAGE = "success"
ENVELOPE_KEYS = {"code", "messgae", "data"}


def success_body(data: Any) -> dict[str, Any]:
    return {"code": SUCCESS_CODE, "messgae": SUCCESS_MESSAGE, "data": data}


def is_envelope(payload: Any) -> bool:
    return isinstance(payload, dict) and set(payload.keys()) == ENVELOPE_KEYS


class ApiEnvelopeMiddleware(BaseHTTPMiddleware):
    """把应用返回的所有 JSON 统一包装成 default.json 规定的格式。"""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        # 文档/OpenAPI schema 本身不是业务接口，不能被包一层（否则 Swagger 无法解析）
        if (
            path == "/api/openapi"
            or path == "/api/docs"
            or path.startswith("/api/docs/")
            or path == "/api/redoc"
        ):
            return response
        content_type = (response.headers.get("content-type") or "").lower()
        if not content_type.startswith("application/json"):
            return response

        body = b""
        async for chunk in response.body_iterator:
            body += chunk
        try:
            payload = json.loads(body) if body else None
        except Exception:  # noqa: BLE001
            # 如果后端返回了非法 JSON，保持原始内容，避免吞掉错误
            headers = {
                k: v
                for k, v in response.headers.items()
                if k.lower() not in {"content-length", "content-type"}
            }
            return Response(
                content=body,
                status_code=response.status_code,
                headers=headers,
                media_type="application/json",
            )

        if is_envelope(payload):
            envelope = payload
        elif response.status_code >= 400:
            message = ""
            if isinstance(payload, dict):
                message = str(
                    payload.get("messgae")
                    or payload.get("message")
                    or payload.get("detail")
                    or ""
                )
            envelope = {
                "code": response.status_code,
                "messgae": message or "请求失败，请稍后重试",
                "data": None,
            }
        else:
            envelope = success_body(payload)

        headers = {
            k: v
            for k, v in response.headers.items()
            if k.lower() not in {"content-length", "content-type"}
        }
        return JSONResponse(
            content=envelope,
            status_code=response.status_code,
            headers=headers,
        )

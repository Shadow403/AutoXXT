"""统一错误响应：与 default.json 一致的外层 {code, messgae, data}。

- 成功：{"code": 0, "messgae": "success", "data": ...}；
- 失败：{"code": HTTP状态码(非0), "messgae": 中文错误消息, "data": 错误详情或 null}；
- HTTP 状态码仍保持真实的 4xx/5xx；
- 字段名 ``messgae`` 严格按 backend/tests/default.json 的拼写。
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.utils.logger import logger

STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    408: "REQUEST_TIMEOUT",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "TOO_MANY_REQUESTS",
    500: "INTERNAL_ERROR",
    502: "BAD_GATEWAY",
    503: "SERVICE_UNAVAILABLE",
    504: "GATEWAY_TIMEOUT",
}

DEFAULT_MESSAGES: dict[int, str] = {
    400: "请求参数有误，请检查后重试",
    401: "登录已失效，请重新登录",
    403: "没有权限执行该操作",
    404: "请求的资源不存在",
    405: "请求方法不被允许",
    408: "请求超时，请稍后重试",
    409: "当前操作与已有数据冲突，请刷新后重试",
    413: "文件过大，超出允许范围",
    415: "该文件格式暂不支持在线预览，请下载后查看",
    422: "提交的内容格式有误，请检查后重试",
    429: "操作过于频繁，请稍后再试",
    500: "服务器处理失败，请稍后重试",
    502: "服务暂时不可用，请稍后重试",
    503: "服务暂时不可用，请稍后重试",
    504: "服务响应超时，请稍后重试",
}

# Starlette 默认英文提示 -> 中文兜底
_DEFAULT_DETAIL_OVERRIDES = {
    "Not Found": "请求的资源不存在",
    "Method Not Allowed": "请求方法不被允许",
    "Internal Server Error": "服务器处理失败，请稍后重试",
    "Unauthorized": "登录已失效，请重新登录",
    "Forbidden": "没有权限执行该操作",
    "Bad Request": "请求参数有误，请检查后重试",
}


def build_error_body(
    message: str,
    *,
    status: int,
    code: str | None = None,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    data: Any = None
    if errors:
        data = {"errors": errors}
    body: dict[str, Any] = {
        "code": status,
        "messgae": message,
        "data": data,
    }
    return body


def _format_validation_errors(errors: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    parts: list[str] = []
    simplified: list[dict[str, Any]] = []
    for err in errors[:5]:
        raw_loc = err.get("loc") or []
        loc = ".".join(
            str(part) for part in raw_loc if part not in {"body", "query", "path"}
        )
        msg = str(err.get("msg") or "格式不正确")
        if msg == "Field required":
            msg = "不能为空"
        elif msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        elif msg.startswith("Input should be"):
            msg = "格式或类型不正确"
        elif msg.startswith("String should"):
            msg = "文本格式不符合要求"
        elif msg.startswith("Boolean"):
            msg = "必须是布尔值"
        elif msg.startswith("JSON"):
            msg = "JSON 格式不正确"
        parts.append(f"{loc}：{msg}" if loc else msg)
        simplified.append({"field": loc, "message": msg, "type": err.get("type", "")})
    message = "提交的内容格式有误：" + "；".join(parts) if parts else "提交的内容格式有误，请检查后重试"
    return message, simplified


def _extract_http_detail(exc: StarletteHTTPException) -> tuple[str, str | None, dict[str, str] | None]:
    detail: Any = exc.detail
    code: str | None = None
    extra_headers: dict[str, str] | None = None
    if isinstance(detail, dict):
        message = str(
            detail.get("message")
            or detail.get("detail")
            or DEFAULT_MESSAGES.get(exc.status_code, "请求失败")
        )
        code = str(detail.get("code") or "") or None
    elif isinstance(detail, str) and detail.strip():
        message = _DEFAULT_DETAIL_OVERRIDES.get(detail.strip(), detail.strip())
    else:
        message = DEFAULT_MESSAGES.get(exc.status_code, "请求失败")
    raw_headers = getattr(exc, "headers", None)
    if isinstance(raw_headers, dict):
        extra_headers = {str(k): str(v) for k, v in raw_headers.items()}
    return message, code, extra_headers


def setup_exception_handlers(app: FastAPI) -> None:
    """在 FastAPI 应用上注册统一错误响应处理器。"""

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        message, code, headers = _extract_http_detail(exc)
        if exc.status_code >= 500:
            logger.error(
                "HTTP {} {} {}", exc.status_code, request.method, request.url.path
            )
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_body(message, status=exc.status_code, code=code),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        message, simplified = _format_validation_errors(list(exc.errors() or []))
        return JSONResponse(
            status_code=422,
            content=build_error_body(
                message,
                status=422,
                code="VALIDATION_ERROR",
                errors=simplified,
            ),
        )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理异常：{} {}", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content=build_error_body(
                "服务器处理失败，请稍后重试",
                status=500,
                code="INTERNAL_ERROR",
            ),
        )

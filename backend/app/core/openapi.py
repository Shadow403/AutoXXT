"""OpenAPI 文档与实际统一 JSON 输出保持一致。

运行时由 ApiEnvelopeMiddleware 把所有 JSON 响应包成 default.json 规定的
``{"code", "messgae", "data"}``；这里同步修改 /api/openapi 的 schema 与示例，
让 Swagger UI / ReDoc 展示真实输出模型，而不是裸模型和 FastAPI 默认 422。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.core.branding import get_branding

_DOWNLOAD = "application/octet-stream"
_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_BINARY = {"type": "string", "format": "binary"}

# 这些接口 200 返回的是二进制/文件流，而不是 JSON
_BINARY_200: dict[str, dict[str, Any]] = {
    "/api/assignments/{assignment_id}/templates/{template_id}/download": {
        _DOWNLOAD: {"schema": _BINARY}
    },
    "/api/assignments/{assignment_id}/templates/{template_id}/preview": {
        "application/pdf": {"schema": _BINARY},
        "image/png": {"schema": _BINARY},
        "image/jpeg": {"schema": _BINARY},
        "image/webp": {"schema": _BINARY},
        "image/gif": {"schema": _BINARY},
    },
    "/api/attachments/{objectid}/download": {
        _DOWNLOAD: {"schema": _BINARY}
    },
    "/api/attachments/{objectid}/preview": {
        "application/pdf": {"schema": _BINARY},
        "image/png": {"schema": _BINARY},
        "image/jpeg": {"schema": _BINARY},
        "image/webp": {"schema": _BINARY},
        "image/gif": {"schema": _BINARY},
    },
    "/api/reports/{report_id}/docx": {
        _DOCX: {"schema": _BINARY}
    },
    "/api/reports/{report_id}/submission-files/{index}/download": {
        _DOWNLOAD: {"schema": _BINARY}
    },
    "/api/reports/{report_id}/submission-files/{index}/preview": {
        "application/pdf": {"schema": _BINARY},
        "image/png": {"schema": _BINARY},
        "image/jpeg": {"schema": _BINARY},
        "image/webp": {"schema": _BINARY},
        "image/gif": {"schema": _BINARY},
    },
}

_VALIDATION_EXAMPLE = {
    "code": 422,
    "messgae": "提交的内容格式有误：username：不能为空；password：不能为空",
    "data": {
        "errors": [
            {"field": "username", "message": "不能为空", "type": "missing"},
            {"field": "password", "message": "不能为空", "type": "missing"},
        ]
    },
}
_ERROR_EXAMPLE = {"code": 404, "messgae": "请求的资源不存在", "data": None}


def _sample(schema: Any, components: dict[str, Any], depth: int = 0) -> Any:
    """根据 JSON Schema 生成便于阅读的示例值（解析 $ref、anyOf、数组等）。"""
    if not isinstance(schema, dict) or depth > 9:
        return None
    if "$ref" in schema:
        name = str(schema["$ref"]).rsplit("/", 1)[-1]
        return _sample(components.get(name, {}), components, depth + 1)
    if "example" in schema:
        return deepcopy(schema["example"])
    if isinstance(schema.get("examples"), list) and schema["examples"]:
        return deepcopy(schema["examples"][0])
    if "default" in schema and schema["default"] is not None:
        return deepcopy(schema["default"])
    if "allOf" in schema:
        merged: dict[str, Any] = {}
        for sub in schema["allOf"]:
            value = _sample(sub, components, depth + 1)
            if isinstance(value, dict):
                merged.update(value)
        return merged
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [x for x in schema[key] if not (isinstance(x, dict) and x.get("type") == "null")]
            return _sample(options[0], components, depth + 1) if options else None
    typ = schema.get("type")
    if isinstance(typ, list):
        typ = next((x for x in typ if x != "null"), None)
    if typ == "null":
        return None
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    if typ == "object" or "properties" in schema:
        props = schema.get("properties") or {}
        if props:
            return {name: _sample(prop, components, depth + 1) for name, prop in props.items()}
        additional = schema.get("additionalProperties")
        if isinstance(additional, dict):
            return {"key": _sample(additional, components, depth + 1)}
        if additional is True:
            return {"ok": True}
        return {}
    if typ == "array":
        item = _sample(schema.get("items") or {}, components, depth + 1)
        return [item] if item is not None else []
    if typ == "string":
        fmt = schema.get("format")
        if fmt == "date-time":
            return "2026-12-16T00:00:00"
        if fmt == "date":
            return "2026-12-16"
        return "string"
    if typ == "integer":
        return 1
    if typ == "number":
        return 1.0
    if typ == "boolean":
        return True
    return None


def _success_schema(data_schema: Any, title: str) -> dict[str, Any]:
    return {
        "title": title,
        "type": "object",
        "properties": {
            "code": {
                "type": "integer",
                "title": "Code",
                "description": "业务状态码：0 表示成功；非 0 为错误（等于 HTTP 状态码）",
                "example": 0,
            },
            "messgae": {
                "type": "string",
                "title": "Messgae",
                "description": "提示消息；字段名严格按 default.json 原样拼写为 messgae",
                "example": "success",
            },
            "data": data_schema,
        },
        "required": ["code", "messgae", "data"],
    }


def _install_standard_components(spec: dict[str, Any]) -> dict[str, Any]:
    components = spec.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    schemas["ApiValidationErrorItem"] = {
        "title": "ApiValidationErrorItem",
        "type": "object",
        "properties": {
            "field": {"type": "string", "title": "Field", "example": "username"},
            "message": {"type": "string", "title": "Message", "example": "不能为空"},
            "type": {"type": "string", "title": "Type", "example": "missing"},
        },
        "required": ["field", "message", "type"],
    }
    schemas["ApiErrorData"] = {
        "title": "ApiErrorData",
        "type": "object",
        "properties": {
            "errors": {
                "type": "array",
                "title": "Errors",
                "items": {"$ref": "#/components/schemas/ApiValidationErrorItem"},
            }
        },
        "required": ["errors"],
    }
    schemas["ApiErrorEnvelope"] = {
        "title": "ApiErrorEnvelope",
        "description": "统一错误响应外层：与 default.json 一致，code 为 HTTP 状态码，data 为 null 或错误详情",
        "type": "object",
        "properties": {
            "code": {
                "type": "integer",
                "title": "Code",
                "description": "HTTP 状态码；0 仅用于成功，错误时为 4xx/5xx",
                "example": 404,
            },
            "messgae": {
                "type": "string",
                "title": "Messgae",
                "description": "可直接展示的中文错误信息（字段名按 default.json 原样拼写）",
                "example": "请求的资源不存在",
            },
            "data": {
                "title": "Data",
                "description": "普通错误为 null；参数校验失败时为 {errors: [...]}",
                "anyOf": [
                    {"$ref": "#/components/schemas/ApiErrorData"},
                    {"type": "null"},
                ],
                "example": None,
            },
        },
        "required": ["code", "messgae", "data"],
    }
    # FastAPI 默认的 422 模型不再使用（已全部替换为 ApiErrorEnvelope）
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    return spec


def build_openapi_schema(app: FastAPI) -> dict[str, Any]:
    """在 FastAPI 自动生成的 schema 上统一包装响应模型与示例。"""
    spec = get_openapi(
        title=app.title,
        version=app.version,
        openapi_version=app.openapi_version,
        description=app.description,
        routes=app.routes,
    )
    spec = _install_standard_components(spec)
    branding = get_branding()
    info = spec.setdefault("info", {})
    info["title"] = branding["name"]
    info["description"] = branding["description"]
    info["version"] = branding["version"]
    components = spec.get("components", {}).get("schemas", {})
    for path, methods in (spec.get("paths") or {}).items():
        for method, op in methods.items():
            if method not in {"get", "post", "put", "patch", "delete", "head", "options"}:
                continue
            responses = op.setdefault("responses", {})
            # 1) 成功响应：业务 JSON 包装；文件流接口改为二进制媒体类型
            success = responses.get("200")
            if isinstance(success, dict):
                if path in _BINARY_200:
                    success["content"] = deepcopy(_BINARY_200[path])
                    success["description"] = "二进制文件/预览内容（非 JSON，不经过统一 JSON 外层）"
                else:
                    content = success.get("content") or {}
                    if "application/json" in content:
                        media = content["application/json"]
                        original = media.get("schema") or {}
                        op_id = str(op.get("operationId") or f"{method}_{path}")
                        media["schema"] = _success_schema(
                            deepcopy(original), f"StandardSuccessEnvelope_{op_id}"
                        )
                        sample_data = _sample(original, components)
                        if path == "/api/status" and method == "get":
                            sample_data = {
                                "status": "ok",
                                "version": app.version,
                                "online_users": 1,
                                "uptime_seconds": 123,
                                "uptime": "00:02:03",
                                "started_at": "2026-12-16T00:00:00+08:00",
                                "server_time": "2026-12-16T00:02:03+08:00",
                            }
                        elif path == "/api/app-info" and method == "get":
                            sample_data = get_branding()
                        media["example"] = {
                            "code": 0,
                            "messgae": "success",
                            "data": sample_data,
                        }
                        success["description"] = "成功响应（统一 JSON 外层 {code, messgae, data}）"
            # 2) 参数校验失败：替换 FastAPI 默认 HTTPValidationError
            responses["422"] = {
                "description": "参数校验失败（统一错误外层，data.errors 为字段错误列表）",
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/ApiErrorEnvelope"},
                        "example": deepcopy(_VALIDATION_EXAMPLE),
                    }
                },
            }
            # 3) 其他错误（400/401/403/404/405/500 等）：统一错误外层
            responses.setdefault(
                "default",
                {
                    "description": "错误响应（HTTP 4xx/5xx；code 与 HTTP 状态码一致，普通错误 data=null）",
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/ApiErrorEnvelope"},
                            "example": deepcopy(_ERROR_EXAMPLE),
                        }
                    },
                },
            )
    return spec


def install_openapi(app: FastAPI) -> None:
    """给 app 安装带统一外层的自定义 openapi()。"""

    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema:
            spec = app.openapi_schema
        else:
            spec = build_openapi_schema(app)
            app.openapi_schema = spec
        # 品牌配置 / VERSION 修改后无需重启，刷新 OpenAPI 与文档即可看到最新值
        branding = get_branding()
        app.title = branding["name"]
        app.description = branding["description"]
        app.version = branding["version"]
        info = spec.setdefault("info", {})
        info["title"] = branding["name"]
        info["description"] = branding["description"]
        info["version"] = branding["version"]
        try:
            app_info_media = spec["paths"]["/api/app-info"]["get"]["responses"]["200"]["content"]["application/json"]
            app_info_media["example"] = {"code": 0, "messgae": "success", "data": dict(branding)}
        except Exception:  # noqa: BLE001
            pass
        return spec

    app.openapi = custom_openapi  # type: ignore[method-assign]

"""OpenAPI 响应模型必须与实际统一外层输出一致（code/messgae/data）。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

BINARY_PATHS = {
    "/api/assignments/{assignment_id}/templates/{template_id}/download",
    "/api/assignments/{assignment_id}/templates/{template_id}/preview",
    "/api/attachments/{objectid}/download",
    "/api/attachments/{objectid}/preview",
    "/api/reports/{report_id}/docx",
    "/api/reports/{report_id}/submission-files/{index}/download",
    "/api/reports/{report_id}/submission-files/{index}/preview",
}
NON_JSON_200 = {
    "/api/reports/{report_id}/markdown",  # text/plain
    "/api/reports/{report_id}/preview",  # text/html
}
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _spec() -> dict:
    r = TestClient(app).get("/api/openapi")
    assert r.status_code == 200
    return r.json()


def test_every_json_success_model_is_standard_envelope_with_example() -> None:
    spec = _spec()
    checked = 0
    for path, methods in spec["paths"].items():
        if path in BINARY_PATHS or path in NON_JSON_200:
            continue
        for method, op in methods.items():
            if method not in HTTP_METHODS:
                continue
            res = op["responses"]["200"]
            media = res["content"].get("application/json")
            assert media is not None, (method, path)
            schema = media["schema"]
            assert schema["type"] == "object"
            assert set(schema["properties"].keys()) == {"code", "messgae", "data"}
            assert schema["required"] == ["code", "messgae", "data"]
            assert schema["properties"]["code"]["example"] == 0
            assert schema["properties"]["messgae"]["example"] == "success"
            example = media["example"]
            assert set(example.keys()) == {"code", "messgae", "data"}
            assert example["code"] == 0 and example["messgae"] == "success"
            checked += 1
    # 原 /health 与 /api/version 合并为 /api/status 后少一个 JSON 接口
    assert checked >= 28


def test_qr_status_model_and_example_show_actual_data_inside_envelope() -> None:
    spec = _spec()
    media = spec["paths"]["/api/auth/qr/status"]["post"]["responses"]["200"]["content"]["application/json"]
    data_schema = media["schema"]["properties"]["data"]
    assert data_schema == {"$ref": "#/components/schemas/QrStatusResponse"}
    example = media["example"]
    assert example["code"] == 0 and example["messgae"] == "success"
    assert "status" in example["data"] and "nickname" in example["data"]


def test_list_success_model_keeps_array_data_schema_and_example() -> None:
    spec = _spec()
    media = spec["paths"]["/api/assignments"]["get"]["responses"]["200"]["content"]["application/json"]
    data_schema = media["schema"]["properties"]["data"]
    assert data_schema["type"] == "array"
    assert data_schema["items"] == {"$ref": "#/components/schemas/Assignment"}
    assert isinstance(media["example"]["data"], list)
    assert "assignment_id" in media["example"]["data"][0]


def test_validation_error_uses_standard_error_envelope_not_fastapi_default() -> None:
    spec = _spec()
    schemas = spec["components"]["schemas"]
    assert "HTTPValidationError" not in schemas
    assert "ValidationError" not in schemas
    assert {"ApiValidationErrorItem", "ApiErrorData", "ApiErrorEnvelope"} <= set(schemas.keys())
    err = schemas["ApiErrorEnvelope"]
    assert set(err["properties"].keys()) == {"code", "messgae", "data"}
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            if method not in HTTP_METHODS:
                continue
            r422 = op["responses"]["422"]
            media = r422["content"]["application/json"]
            assert media["schema"] == {"$ref": "#/components/schemas/ApiErrorEnvelope"}
            example = media["example"]
            assert example["code"] == 422
            assert isinstance(example["messgae"], str) and "格式有误" in example["messgae"]
            assert isinstance(example["data"]["errors"], list) and example["data"]["errors"]
            assert set(example["data"]["errors"][0].keys()) == {"field", "message", "type"}
            default = op["responses"]["default"]["content"]["application/json"]
            assert default["schema"] == {"$ref": "#/components/schemas/ApiErrorEnvelope"}
            assert default["example"]["code"] == 404 and default["example"]["data"] is None


def test_binary_success_endpoints_are_not_advertised_as_json() -> None:
    spec = _spec()
    for path in BINARY_PATHS:
        method = "get"
        res = spec["paths"][path][method]["responses"]["200"]
        assert "application/json" not in res["content"], path
        for media in res["content"].values():
            assert media["schema"]["format"] == "binary"
    docx = spec["paths"]["/api/reports/{report_id}/docx"]["get"]["responses"]["200"]["content"]
    assert "application/vnd.openxmlformats-officedocument.wordprocessingml.document" in docx
    preview = spec["paths"]["/api/reports/{report_id}/submission-files/{index}/preview"]["get"]["responses"]["200"]["content"]
    assert "application/pdf" in preview and "image/png" in preview


def test_merged_server_status_example_matches_real_payload() -> None:
    spec = _spec()
    assert "/health" not in spec["paths"]
    assert "/api/version" not in spec["paths"]
    media = spec["paths"]["/api/status"]["get"]["responses"]["200"]["content"]["application/json"]
    example = media["example"]
    assert example["code"] == 0 and example["messgae"] == "success"
    data = example["data"]
    assert data["status"] == "ok"
    assert data["version"] == app.version
    assert set(data.keys()) == {
        "status",
        "version",
        "online_users",
        "uptime_seconds",
        "uptime",
        "started_at",
        "server_time",
    }
    data_schema = media["schema"]["properties"]["data"]
    assert data_schema == {"$ref": "#/components/schemas/ServerStatus"}
    props = spec["components"]["schemas"]["ServerStatus"]["properties"]
    assert {"online_users", "uptime", "uptime_seconds", "version", "status"} <= set(props.keys())


def test_all_refs_resolve_after_openapi_transform() -> None:
    spec = _spec()
    schemas = spec["components"]["schemas"]

    def walk(node):
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                assert ref.rsplit("/", 1)[-1] in schemas, ref
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(spec)


def test_openapi_declares_unified_bearer_auth_and_removes_manual_header() -> None:
    spec = _spec()
    schemes = spec["components"]["securitySchemes"]
    assert "BearerAuth" in schemes
    scheme = schemes["BearerAuth"]
    assert scheme["type"] == "http" and scheme["scheme"] == "bearer"
    assert scheme["bearerFormat"] == "Session Token"
    assert "Authorize" in scheme["description"]

    # 公开接口不要求登录，其余业务接口统一要求 BearerAuth；不再暴露手输 authorization 参数
    public = {
        ("post", "/api/auth/qr/create"),
        ("post", "/api/auth/qr/status"),
        ("post", "/api/auth/password"),
        ("post", "/api/auth/restore"),
        ("get", "/api/status"),
        ("get", "/api/app-info"),
    }
    protected = 0
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            if method not in HTTP_METHODS:
                continue
            params = op.get("parameters", [])
            assert not any(p.get("name", "").lower() == "authorization" for p in params), (method, path)
            assert not any(p.get("in") == "header" for p in params), (method, path)
            if (method, path) in public:
                assert not op.get("security"), (method, path)
            else:
                assert op.get("security") == [{"BearerAuth": []}], (method, path)
                protected += 1
    assert protected >= 30

"""统一错误响应测试：default.json 外层格式 + HTTPException / 校验错误 / 404 / 405 / 401。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def _assert_failed_envelope(body: dict, *, code: int, message: str | None = None) -> None:
    assert set(body.keys()) == {"code", "messgae", "data"}
    assert body["code"] == code
    assert body["code"] != 0
    if message is not None:
        assert body["messgae"] == message
    assert isinstance(body["messgae"], str) and body["messgae"]


def test_http_exception_returns_unified_error_envelope() -> None:
    client = TestClient(app)
    r = client.post("/api/auth/qr/status", json={"session_id": "not_exist_session"})
    assert r.status_code == 404
    _assert_failed_envelope(r.json(), code=404, message="会话不存在")
    assert r.json()["data"] is None

    # 空 session_id 不再触发未处理异常，而是标准 400
    r = client.post("/api/auth/qr/status", json={})
    assert r.status_code == 400
    _assert_failed_envelope(r.json(), code=400, message="缺少 session_id 参数")


def test_unknown_route_and_method_return_unified_chinese_errors() -> None:
    client = TestClient(app)
    r = client.get("/api/definitely-missing")
    assert r.status_code == 404
    _assert_failed_envelope(r.json(), code=404, message="请求的资源不存在")

    r = client.get("/api/auth/qr/create")
    assert r.status_code == 405
    _assert_failed_envelope(r.json(), code=405, message="请求方法不被允许")


def test_validation_error_is_normalized_to_chinese_message() -> None:
    client = TestClient(app)
    r = client.post("/api/auth/password", json={})
    assert r.status_code == 422
    body = r.json()
    _assert_failed_envelope(body, code=422)
    assert body["messgae"].startswith("提交的内容格式有误")
    assert "username" in body["messgae"]
    assert "password" in body["messgae"]
    errors = body["data"]["errors"]
    assert isinstance(errors, list) and len(errors) >= 2
    assert errors[0]["field"]
    assert errors[0]["message"] == "不能为空"


def test_unauthorized_uses_unified_error_envelope() -> None:
    client = TestClient(app)
    r = client.get("/api/notices")
    assert r.status_code == 401
    body = r.json()
    _assert_failed_envelope(body, code=401)
    assert body["data"] is None

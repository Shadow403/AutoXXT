"""合并后的服务器状态接口：/api/status 返回在线人数、运行时间、版本等信息。"""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi.testclient import TestClient

from app.core.storage import sessions_store
from app.main import _format_uptime, app
from app.services.session import session_manager


def test_status_returns_server_info_in_standard_envelope() -> None:
    client = TestClient(app)
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"code", "messgae", "data"}
    assert body["code"] == 0 and body["messgae"] == "success"
    data = body["data"]
    assert data["status"] == "ok"
    assert data["version"] == app.version
    assert isinstance(data["online_users"], int) and data["online_users"] >= 0
    assert isinstance(data["uptime_seconds"], int) and data["uptime_seconds"] >= 0
    assert isinstance(data["uptime"], str)
    assert datetime.fromisoformat(data["started_at"])
    assert datetime.fromisoformat(data["server_time"])


def test_online_users_counts_distinct_confirmed_accounts() -> None:
    baseline = session_manager.online_user_count()
    tokens = [f"pytestonline{uuid.uuid4().hex[:10]}" for _ in range(3)]
    uids = [f"uid_a_{uuid.uuid4().hex[:6]}", f"uid_b_{uuid.uuid4().hex[:6]}"]
    sessions_store.save(tokens[0], {"confirmed": True, "uid": uids[0], "nickname": "A"})
    sessions_store.save(tokens[1], {"confirmed": True, "uid": uids[0], "nickname": "A-重复登录"})
    sessions_store.save(tokens[2], {"confirmed": True, "uid": uids[1], "nickname": "B"})
    pending = f"pytestonline_pending_{uuid.uuid4().hex[:8]}"
    sessions_store.save(pending, {"confirmed": False, "uuid": "x"})
    try:
        # A 有两个会话只算 1 人；B 算 1 人；未确认会话不计
        assert session_manager.online_user_count() == baseline + 2
        data = TestClient(app).get("/api/status").json()["data"]
        assert data["online_users"] == baseline + 2
    finally:
        for t in [*tokens, pending]:
            sessions_store.delete(t)


def test_uptime_formatting() -> None:
    assert _format_uptime(0) == "00:00:00"
    assert _format_uptime(59) == "00:00:59"
    assert _format_uptime(3661) == "01:01:01"
    assert _format_uptime(90061) == "1天 01:01:01"
    assert _format_uptime(-5) == "00:00:00"

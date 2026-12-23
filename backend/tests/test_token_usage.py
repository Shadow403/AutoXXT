"""AI Token 用量记录、用户隔离汇总与 Provider usage 捕获测试。"""
from __future__ import annotations

import asyncio
import uuid

from fastapi.testclient import TestClient

from app.core.storage import sessions_store, token_usage_store
from app.main import app
from app.services import ai_worker
from app.services.token_usage import record_ai_usage, summarize_token_usage, usage_scope


def _cleanup(uid: str) -> None:
    scoped = token_usage_store.for_user(uid)
    for key in scoped.keys():
        scoped.delete(key)


def test_record_ai_usage_is_scoped_and_summarized() -> None:
    uid = f"pytest-token-{uuid.uuid4().hex[:8]}"
    other = f"pytest-token-{uuid.uuid4().hex[:8]}"
    try:
        with usage_scope(uid, "docx", assignment_id="a1"):
            event = record_ai_usage(
                {"prompt_tokens": 1200, "completion_tokens": 300, "total_tokens": 1500},
                model="deepseek-chat",
            )
        assert event and event["total_tokens"] == 1500
        with usage_scope(uid, "answer", task_id="t1"):
            record_ai_usage(
                {"prompt_tokens": 250, "completion_tokens": 150, "total_tokens": 400},
                model="deepseek-chat",
            )
        summary = summarize_token_usage(uid)
        assert summary["total"]["total_tokens"] == 1900
        assert summary["total"]["prompt_tokens"] == 1450
        assert summary["total"]["completion_tokens"] == 450
        assert summary["total"]["calls"] == 2
        assert summary["today"]["total_tokens"] == 1900
        assert set(summary["by_scene"]) == {"docx", "answer"}
        assert summary["by_scene"]["docx"]["total_tokens"] == 1500
        assert summary["by_model"]["deepseek-chat"]["calls"] == 2
        # 其他用户（隔离）看不到
        assert summarize_token_usage(other)["total"]["total_tokens"] == 0
        # Provider 未返回 usage 时按字符估算并标记
        with usage_scope(uid, "other"):
            estimated = record_ai_usage(None, model="x", prompt_text="测试输入" * 10, completion_text="结果")
        assert estimated and estimated["estimated"] is True
        assert estimated["total_tokens"] > 0
    finally:
        _cleanup(uid)
        _cleanup(other)


def test_usage_summary_api_is_isolated_by_account() -> None:
    uid_a = f"pytest-usage-a-{uuid.uuid4().hex[:8]}"
    uid_b = f"pytest-usage-b-{uuid.uuid4().hex[:8]}"
    token_a = f"pytestusagetoken{uuid.uuid4().hex[:8]}"
    token_b = f"pytestusagetoken{uuid.uuid4().hex[:8]}"
    sessions_store.save(token_a, {"confirmed": True, "uid": uid_a, "nickname": "用量A"})
    sessions_store.save(token_b, {"confirmed": True, "uid": uid_b, "nickname": "用量B"})
    client = TestClient(app)
    try:
        with usage_scope(uid_a, "docx"):
            record_ai_usage({"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}, model="m")
        with usage_scope(uid_b, "answer"):
            record_ai_usage({"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}, model="m")
        ra = client.get("/api/usage/summary", headers={"Authorization": f"Bearer {token_a}"})
        rb = client.get("/api/usage/summary", headers={"Authorization": f"Bearer {token_b}"})
        assert ra.status_code == 200 and ra.json()["data"]["total"]["total_tokens"] == 150
        assert rb.status_code == 200 and rb.json()["data"]["total"]["total_tokens"] == 15
        # 未登录不可访问
        assert client.get("/api/usage/summary").status_code == 401
    finally:
        _cleanup(uid_a)
        _cleanup(uid_b)
        sessions_store.delete(token_a)
        sessions_store.delete(token_b)


def test_provider_chat_records_usage_from_response(monkeypatch) -> None:
    uid = f"pytest-provider-usage-{uuid.uuid4().hex[:8]}"
    seen: list[dict] = []

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            seen.append(json)
            return FakeResponse()

    monkeypatch.setattr(ai_worker.httpx, "AsyncClient", FakeClient)
    provider = object.__new__(ai_worker.OpenAICompatibleProvider)
    provider.base_url = "https://example.invalid/v1"
    provider.api_key = "test-key"
    provider.model = "deepseek-chat"
    provider.timeout = 5
    try:
        with usage_scope(uid, "answer"):
            msg = asyncio.run(provider._chat([{"role": "user", "content": "hi"}]))
        assert msg["content"] == "ok"
        summary = summarize_token_usage(uid)
        assert summary["total"]["total_tokens"] == 120
        assert summary["by_scene"]["answer"]["total_tokens"] == 120
        assert summary["total"]["estimated_calls"] == 0
    finally:
        _cleanup(uid)

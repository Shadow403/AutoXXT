"""出站请求节流 / 重试 / 学习通截止时间缓存复用测试。"""
from __future__ import annotations

import asyncio
import time

import httpx

from app.models.schemas import Assignment
from app.services import ai_worker
from app.services import chaoxing as chaoxing_module
from app.services.outbound_throttle import RequestThrottle, ThrottledTransport


def test_request_throttle_limits_concurrency_and_spacing() -> None:
    throttle = RequestThrottle("pytest-spacing", per_key_concurrency=2, min_interval=0.05)
    starts: list[float] = []
    active = 0
    max_active = 0

    async def worker() -> None:
        nonlocal active, max_active
        async with throttle.slot("same-account"):
            active += 1
            max_active = max(max_active, active)
            starts.append(time.monotonic())
            await asyncio.sleep(0.075)
            active -= 1

    async def main() -> None:
        await asyncio.gather(*(worker() for _ in range(4)))

    asyncio.run(main())
    assert max_active <= 2
    starts.sort()
    # 相邻请求起始至少拉开间隔（保留少量调度误差）
    assert starts[1] - starts[0] >= 0.035


def test_throttled_transport_retries_get_on_429() -> None:
    class FlakyTransport(httpx.AsyncBaseTransport):
        def __init__(self) -> None:
            self.calls = 0

        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            self.calls += 1
            if self.calls == 1:
                return httpx.Response(429, headers={"Retry-After": "0"}, request=request)
            return httpx.Response(200, content=b"ok", request=request)

        async def aclose(self) -> None:
            pass

    inner = FlakyTransport()
    throttle = RequestThrottle("pytest-retry", per_key_concurrency=1, min_interval=0)
    transport = ThrottledTransport(
        inner, throttle, "account-a", max_retries=2, base_delay=0.01, max_delay=0.03
    )

    async def main() -> httpx.Response:
        async with httpx.AsyncClient(transport=transport) as client:
            return await client.get("https://example.test/data")

    response = asyncio.run(main())
    assert response.status_code == 200
    assert inner.calls == 2


def test_resolve_missing_deadlines_reuses_known_cache(monkeypatch) -> None:
    calls: list[str] = []

    class FakeResponse:
        text = "<html><body>作答时间: 12-08 16:45 至 12-13 23:59</body></html>"

    class FakeClient:
        async def get(self, url: str) -> FakeResponse:
            calls.append(url)
            return FakeResponse()

    client = object.__new__(chaoxing_module.ChaoxingClient)
    client._client = FakeClient()  # type: ignore[attr-defined]
    a1 = Assignment(
        assignment_id="known-a1",
        course_id="c1",
        title="已知截止时间",
        status="未提交",
        deadline="",
        url="https://example.test/work/1",
    )
    a2 = Assignment(
        assignment_id="unknown-a2",
        course_id="c1",
        title="需要查询",
        status="未提交",
        deadline="",
        url="https://example.test/work/2",
    )
    asyncio.run(
        client.resolve_missing_deadlines(
            [a1, a2],
            known_deadlines={"known-a1": "2026-12-13 23:59"},
        )
    )
    assert calls == ["https://example.test/work/2"]
    assert a1.deadline == "2026-12-13 23:59"
    assert a2.deadline == "2026-12-13 23:59"


def test_ai_chat_retries_429_and_records_usage_once(monkeypatch) -> None:
    calls: list[str] = []
    usage_records: list[dict] = []

    class FakeAsyncClient:
        def __init__(self, timeout: float | None = None) -> None:
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url: str, *, headers=None, json=None):
            calls.append(url)
            request = httpx.Request("POST", url)
            if len(calls) == 1:
                return httpx.Response(429, headers={"Retry-After": "0"}, request=request)
            return httpx.Response(
                200,
                request=request,
                json={
                    "choices": [{"message": {"role": "assistant", "content": "重试成功"}}],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
                },
            )

    monkeypatch.setattr(ai_worker.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(
        ai_worker,
        "record_ai_usage",
        lambda usage, **kwargs: usage_records.append({"usage": usage, **kwargs}),
    )
    provider = ai_worker.OpenAICompatibleProvider()
    provider.api_key = "pytest-key"
    provider.base_url = "https://ai.example.test/v1"
    provider.model = "pytest-model"
    message = asyncio.run(provider._chat([{"role": "user", "content": "hi"}]))
    assert message["content"] == "重试成功"
    assert len(calls) == 2
    assert len(usage_records) == 1
    assert usage_records[0]["usage"]["total_tokens"] == 12

"""登录二维码预热池：后台提前生成、接口消费时无需等待远端请求。"""
from __future__ import annotations

import asyncio
import time

from app.models.schemas import QrLoginResponse
from app.services import qr_pool
from app.services.session import session_manager


def test_qr_pool_returns_prewarmed_code_without_remote_wait(monkeypatch) -> None:
    calls: list[str] = []
    created_sessions: list[str] = []

    class FakeClient:
        _client = None

        async def create_qr(self, session_id: str) -> QrLoginResponse:
            calls.append(session_id)
            created_sessions.append(session_id)
            return QrLoginResponse(
                session_id=session_id,
                uuid=f"uuid-{session_id}",
                enc="enc-test",
                qr_image="data:image/png;base64,AAAA",
                expire_seconds=120,
            )

        async def close(self) -> None:
            pass

    monkeypatch.setattr(qr_pool, "build_client", lambda data: FakeClient())

    async def scenario() -> tuple[int, QrLoginResponse, float]:
        qr_pool._pool.clear()
        await qr_pool.start_qr_pool()
        try:
            deadline = time.monotonic() + 2.0
            while len(qr_pool._pool) < 1 and time.monotonic() < deadline:
                await asyncio.sleep(0.02)
            calls_before_take = len(calls)
            started = time.perf_counter()
            result = await qr_pool.get_qr_code()
            elapsed_ms = (time.perf_counter() - started) * 1000
            return calls_before_take, result, elapsed_ms
        finally:
            await qr_pool.stop_qr_pool()

    calls_before_take, result, elapsed_ms = asyncio.run(scenario())
    # 获取二维码不应再触发新的远端创建
    assert calls_before_take >= 1
    assert result.session_id in created_sessions
    assert result.qr_image.startswith("data:image/png;base64,")
    assert elapsed_ms < 150
    assert session_manager.get(result.session_id) is not None
    for sid in created_sessions:
        session_manager.store.delete(sid)

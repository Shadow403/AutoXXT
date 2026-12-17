"""学习通远程缓存：命中、强制刷新、并发合并与后台过期刷新测试。"""
from __future__ import annotations

import asyncio
import uuid

from app.services import remote_cache as rc


def test_cache_hit_and_force_refresh() -> None:
    token = uuid.uuid4().hex
    calls: list[int] = []

    async def fetcher():
        calls.append(1)
        return [{"v": len(calls)}]

    async def scenario() -> None:
        first = await rc.get_or_fetch("assignments", token, fetcher)
        second = await rc.get_or_fetch("assignments", token, fetcher)
        assert first == [{"v": 1}]
        assert second == [{"v": 1}]
        assert len(calls) == 1

        forced = await rc.get_or_fetch("assignments", token, fetcher, force=True)
        assert forced == [{"v": 2}]
        assert len(calls) == 2

        warm = await rc.get_or_fetch("assignments", token, fetcher)
        assert warm == [{"v": 2}]
        assert len(calls) == 2

    asyncio.run(scenario())


def test_concurrent_initial_requests_are_merged() -> None:
    token = uuid.uuid4().hex
    calls: list[int] = []

    async def fetcher():
        calls.append(1)
        await asyncio.sleep(0.05)
        return {"v": 1}

    async def scenario() -> None:
        results = await asyncio.gather(
            rc.get_or_fetch("notices", token, fetcher),
            rc.get_or_fetch("notices", token, fetcher),
            rc.get_or_fetch("notices", token, fetcher),
        )
        assert results == [{"v": 1}, {"v": 1}, {"v": 1}]
        assert len(calls) == 1

    asyncio.run(scenario())


def test_stale_cache_returns_immediately_and_refreshes_in_background() -> None:
    token = uuid.uuid4().hex
    calls: list[int] = []

    async def fetcher():
        calls.append(1)
        return {"v": len(calls)}

    async def scenario() -> None:
        first = await rc.get_or_fetch("work_detail", token, fetcher, fresh_seconds=0)
        assert first == {"v": 1}
        # fresh_seconds=0 时缓存视为过期：立即返回旧值，同时后台刷新
        stale = await rc.get_or_fetch("work_detail", token, fetcher, fresh_seconds=0)
        assert stale == {"v": 1}
        for _ in range(40):
            await asyncio.sleep(0.02)
            if len(calls) >= 2:
                break
        await asyncio.sleep(0.05)
        assert len(calls) == 2
        fresh = await rc.get_or_fetch("work_detail", token, fetcher, fresh_seconds=600)
        assert fresh == {"v": 2}

    asyncio.run(scenario())

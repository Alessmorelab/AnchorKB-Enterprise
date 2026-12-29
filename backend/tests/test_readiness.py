"""就绪探测只检查连通性，不读取管理员页面的容量统计。"""

import asyncio
from unittest.mock import AsyncMock

import pytest

from app.services import system_status


@pytest.mark.asyncio
async def test_ready_uses_lightweight_probes(monkeypatch):
    session = AsyncMock()
    session.scalar.return_value = 1
    redis = AsyncMock()
    redis.ping.return_value = True
    monkeypatch.setattr(system_status, "get_redis", lambda: redis)

    assert await system_status.ready(session)
    session.scalar.assert_awaited_once()
    assert str(session.scalar.await_args.args[0]) == "SELECT 1"
    redis.ping.assert_awaited_once_with()
    redis.info.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["error", "timeout", "negative"])
async def test_redis_failure_blocks_readiness(monkeypatch, failure):
    session = AsyncMock()
    session.scalar.return_value = 1
    redis = AsyncMock()
    redis.ping.return_value = False
    if failure == "error":
        redis.ping.side_effect = ConnectionError
    elif failure == "timeout":
        monkeypatch.setattr(system_status, "_PROBE_SECONDS", 0.05)
        redis.ping.side_effect = asyncio.Event().wait
    monkeypatch.setattr(system_status, "get_redis", lambda: redis)

    assert not await asyncio.wait_for(system_status.ready(session), timeout=1)
    redis.ping.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_unexpected_database_response_blocks_readiness(monkeypatch):
    session = AsyncMock()
    session.scalar.return_value = None
    redis = AsyncMock()
    redis.ping.return_value = True
    monkeypatch.setattr(system_status, "get_redis", lambda: redis)

    assert not await system_status.ready(session)

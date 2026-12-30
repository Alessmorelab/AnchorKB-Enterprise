"""登录与 MCP 限流，使用真实 Redis。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core import rate_limiter
from app.core.config import settings
from app.core.exceptions import RateLimitedError
from app.core.rate_limiter import clear_login_attempts, get_rate_limiter, guard_login
from app.mcp_server import tools
from app.mcp_server.server import transport_security
from tests.conftest import needs_redis


@pytest.fixture
def ip():
    return f"ip-{uuid4().hex}"


@needs_redis
@pytest.mark.asyncio
async def test_login_limit_per_account_and_source(redis, ip, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit_per_minute", 3)
    # 并发尝试也不能超过上限
    results = await asyncio.gather(
        *(guard_login("admin", ip) for _ in range(12)), return_exceptions=True
    )
    assert sum(r is None for r in results) == 3
    # 大小写与空格不能绕过
    with pytest.raises(RateLimitedError, match="登录"):
        await guard_login(" ADMIN ", ip)
    # 换一个来源仍可登录，攻击者不能把管理员锁在门外
    await guard_login("admin", ip + "x")


@needs_redis
@pytest.mark.asyncio
async def test_password_spraying_limited_and_success_clears(redis, ip, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_limit_per_minute", 3)
    for i in range(15):
        await guard_login(f"user{i}", ip)
    with pytest.raises(RateLimitedError):
        await guard_login("another", ip)

    for _ in range(3):
        await guard_login("bob", ip + "b")
    await clear_login_attempts("bob", ip + "b")
    await guard_login("bob", ip + "b")


@pytest.mark.asyncio
async def test_login_survives_redis_outage(monkeypatch):
    class Broken:
        async def check(self, *_, **__):
            raise RedisConnectionError("down")

        reset = check

    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(rate_limiter, "get_rate_limiter", Broken)
    await guard_login("admin", "ip")
    await clear_login_attempts("admin", "ip")


@needs_redis
@pytest.mark.asyncio
async def test_mcp_shares_user_limit_and_caps_input(redis, monkeypatch):
    user = SimpleNamespace(id=uuid4(), roles=[], token_version=0)
    monkeypatch.setattr(tools, "still_allowed", AsyncMock(return_value=True))
    asked = []

    async def current_user(_):
        return user

    async def answer(self, question, *, current_user):
        asked.append(question)
        return SimpleNamespace(answer="ok", refused=False, citations=[], trace_id=None)

    monkeypatch.setattr(tools, "resolve_current_user", current_user)
    monkeypatch.setattr(tools, "require_admin", lambda _: None)
    monkeypatch.setattr(tools.ChatService, "answer_for_mcp", answer)
    saved = []

    async def save(user_id, record):
        saved.append((user_id, record["mode"], record["status"]))

    monkeypatch.setattr(tools, "save_trace", save)
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)
    monkeypatch.setattr(settings, "upload_max_size_mb", 1)
    server = FastMCP("test")
    tools.register_tools(server)

    async def ask(question):
        return await server.call_tool("ask_knowledge_base", {"question": question})

    with pytest.raises(ToolError, match="2000"):
        await ask("长" * 2001)
    with pytest.raises(ToolError, match="1MB"):
        await server.call_tool(
            "upload_document",
            {"filename": "a.md", "content_base64": "A" * 1_500_000},
        )
    # REST 与 MCP 共用同一个计数
    await get_rate_limiter().check(f"user:{user.id}")
    await ask("问题")
    with pytest.raises(ToolError, match="过于频繁"):
        await ask("问题")
    assert asked == ["问题"]
    # 外部调用同样计入用量
    assert saved == [(user.id, "mcp", "ok")]


@pytest.mark.asyncio
async def test_mcp_accepts_only_configured_hosts():
    """经反向代理访问时 Host 是对外域名，须显式放行，其余仍拒绝。"""
    server = FastMCP(
        "test",
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        transport_security=transport_security(["kb.example.com"]),
    )
    app = server.streamable_http_app()
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}

    async def status(host, **headers):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://x"
        ) as client:
            headers |= {"Host": host, "Accept": "application/json, text/event-stream"}
            return (await client.post("/", json=body, headers=headers)).status_code

    async with server.session_manager.run():
        assert await status("kb.example.com") == 200
        assert await status("kb.example.com:8443") == 200
        assert await status("127.0.0.1:8100") == 200
        assert await status("evil.example.com") == 421
        assert await status("kb.example.com", Origin="https://evil.example.com") == 403

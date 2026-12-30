"""长问答结束前的凭证、成员资格和来源复核。模型、限流及遥测均不访问外部服务。"""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from app.api.routes import chat
from app.api.schemas.chat import ChatRequest
from app.core.scope import base_id, credential_key_id
from app.db import session as db_session
from app.db.models import ApiKey, DocumentChunk, Membership, User
from app.mcp_server import tools
from app.services import credentials, library
from app.services.chat_service import ChatService, MCPChatAnswer
from tests.conftest import needs_db
from tests.test_chat_stream_db import add_user
from tests.test_documents_db import add_document, chunks_of


def test_missing_or_conflicting_citation_cannot_be_silently_dropped():
    cid = uuid4()
    source = {"chunk_id": str(cid), "quote": "原文"}
    assert library.citation_quotes([]) == {}
    assert library.citation_quotes([source, source]) == {cid: "原文"}
    assert library.citation_quotes([source, {"quote": "无定位"}]) is None
    assert library.citation_quotes([source, {**source, "quote": "改版"}]) is None


@needs_db
@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["token_version", "must_change_password"])
async def test_session_change_interrupts_stream(db, monkeypatch, field):
    monkeypatch.setattr(db_session, "AsyncSessionLocal", db)
    monkeypatch.setattr(chat, "save_trace", AsyncMock())
    user, conversation = await add_user(db)

    async def stream(*args, **kwargs):
        yield {"event": "message_start", "data": {"cache_hit": False}}
        async with db() as session:
            current = await session.get(User, user.id)
            setattr(current, field, True if field == "must_change_password" else 1)
            await session.commit()
        yield {"event": "draft", "data": {"text": "不应输出"}}

    monkeypatch.setattr(ChatService, "stream_answer", stream)
    async with db() as session:
        events = [
            event
            async for event in chat.stream_chat(
                user, None, conversation.id, ChatRequest(question="报销政策？"), session
            )
        ]
    assert [e.event for e in events] == ["message_start", "verify_result", "error"]
    assert events[-1].data["code"] == "revoked"


@needs_db
@pytest.mark.asyncio
async def test_key_identity_expiry_and_session_reset(db, monkeypatch):
    monkeypatch.setattr(db_session, "AsyncSessionLocal", db)
    user, _ = await add_user(db)
    other, _ = await add_user(db)
    async with db() as session:
        key, token = await credentials.create_key(session, user, name="测试", days=None)
        await credentials.resolve_user(session, f"Bearer {token}")
        assert credential_key_id.get() == key.id
        assert await library.still_allowed(user.id, ["*"], {}, 0, key.id)
        assert not await library.still_allowed(other.id, ["*"], {}, 0, key.id)
        key.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()
        assert not await library.still_allowed(user.id, ["*"], {}, 0, key.id)

        monkeypatch.setattr(
            credentials, "decode_access_token", lambda _: (str(user.id), 0)
        )
        await credentials.resolve_user(session, "Bearer test-session")
        assert credential_key_id.get() is None
        assert await library.still_allowed(user.id, ["*"], {}, 0, None)


@needs_db
@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["key", "member", "content", "none"])
async def test_mcp_rechecks_access_after_generation(db, monkeypatch, change):
    monkeypatch.setattr(db_session, "AsyncSessionLocal", db)
    monkeypatch.setattr(tools, "AsyncSessionLocal", db)
    monkeypatch.setattr(tools, "_enforce_rate_limit", AsyncMock())
    monkeypatch.setattr(tools, "spend_daily_question", AsyncMock())
    save = AsyncMock()
    monkeypatch.setattr(tools, "save_trace", save)
    user, _ = await add_user(db)
    doc = await add_document(db, contents=["原政策"])
    [chunk] = await chunks_of(db, doc)
    async with db() as session:
        key, token = await credentials.create_key(
            session, user, name="使用中", days=None
        )
        await credentials.create_key(session, user, name="另一把", days=None)

    async def current_user(_):
        async with db() as session:
            return await credentials.resolve_user(session, f"Bearer {token}")

    async def answer(*args, **kwargs):
        async with db() as session:
            if change == "key":
                await session.delete(await session.get(ApiKey, key.id))
            elif change == "member":
                await session.delete(
                    await session.get(Membership, (base_id.get(), user.id))
                )
            elif change == "content":
                (await session.get(DocumentChunk, chunk.id)).content = "新政策"
            await session.commit()
        return MCPChatAnswer(
            answer="旧答案",
            refused=False,
            citations=[
                dict(
                    ordinal=1,
                    chunk_id=str(chunk.id),
                    document_id=str(doc.id),
                    document_name=doc.name,
                    quote=chunk.content,
                )
            ],
            trace_id=None,
        )

    monkeypatch.setattr(tools, "resolve_current_user", current_user)
    monkeypatch.setattr(ChatService, "answer_for_mcp", answer)
    server = FastMCP("test")
    tools.register_tools(server)
    request = server.call_tool("ask_knowledge_base", {"question": "报销政策？"})
    if change == "none":
        assert "旧答案" in str(await request)
        assert save.await_args.args[1]["status"] == "ok"
    else:
        with pytest.raises(ToolError, match="权限或来源已变更") as error:
            await request
        assert "旧答案" not in str(error.value)
        assert save.await_args.args[1]["status"] == "revoked"

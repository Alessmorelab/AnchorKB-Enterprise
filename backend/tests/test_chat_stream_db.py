"""问答主链路的真实数据库测试：连接占用、停止生成、草稿、限定文档检索。"""

import asyncio
import sys
from contextlib import aclosing
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import anyio
import pytest
import pytest_asyncio
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agent import tools
from app.api.routes import chat as chat_route
from app.api.routes import documents as documents_route
from app.api.schemas.chat import ChatRequest, MessageRead
from app.core.config import settings
from app.core.redis import get_redis
from app.core.scope import base_id, strategy
from app.db.models import (
    Conversation,
    EvaluationRun,
    Experiment,
    Membership,
    Message,
    QueryTrace,
    Role,
    User,
)
from app.db.repositories.conversation_repo import ConversationRepository
from app.ingestion import embedder
from app.llm.prompts import NOT_FOUND_ANSWER, REFUSAL_ANSWER
from app.services import chat_service, run_liveness
from app.services.auth_service import AuthService
from app.services.chat_service import ChatService
from tests.conftest import DATABASE_URL, needs_db, needs_redis
from tests.test_agent import draft, report, use
from tests.test_documents_db import add_document

QUESTION = "对比设备借用期限和会议室预约时长"


@pytest_asyncio.fixture
async def pool(db, monkeypatch):
    """带连接池的引擎，用来观察模型调用期间是否仍占用连接。"""
    engine = create_async_engine(DATABASE_URL, pool_size=5, max_overflow=0)
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    for name, module in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(module, "AsyncSessionLocal"):
            monkeypatch.setattr(module, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(settings, "local_mode", False)
    monkeypatch.setattr(settings, "rerank_enabled", False)
    monkeypatch.setattr(settings, "retrieval_min_score", 0.0)
    embedder._query_cache.clear()
    token = strategy.set("agent")
    yield engine
    strategy.reset(token)
    await engine.dispose()


async def add_user(sessions, tags=("*",)):
    async with sessions() as session:
        name = f"user-{uuid4().hex[:12]}"
        role = Role(name=name, description="", permission_tags=list(tags))
        user = User(username=name, password_hash="x", display_name="测试", roles=[role])
        session.add(user)
        await session.flush()
        conversation = Conversation(title="新对话", user_id=user.id)
        session.add(conversation)
        session.add(
            Membership(library_id=base_id.get(), user_id=user.id, role="reader")
        )
        await session.commit()
        return user, conversation


def scripted(monkeypatch, **overrides):
    return use(
        monkeypatch,
        **{
            "InitialPlan": dict(
                complexity="multi_hop",
                sub_goals=["借用期限", "预约时长"],
                tool_calls=[
                    dict(tool="hybrid_search", query="设备借用期限"),
                    dict(tool="wiki_lookup", query="会议室"),
                ],
            ),
            "ReflectionDecision": dict(action="proceed"),
            "Draft": draft("设备借用最长七天"),
            "Report": report(True),
            **overrides,
        },
    )


async def messages_of(sessions, conversation):
    async with sessions() as session:
        rows = await session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(Message.created_at)
        )
        return [(m.role, m.content) for m in rows]


@needs_db
@pytest.mark.asyncio
async def test_stream_holds_no_connection_while_model_runs(db, pool, monkeypatch):
    await add_document(db, contents=["设备借用最长七天。", "会议室预约最长两小时。"])
    user, conversation = await add_user(db)
    model = scripted(monkeypatch)
    held = []
    structured = model.with_structured_output

    def observed(schema, **kwargs):
        runner = structured(schema, **kwargs)
        original = runner.ainvoke

        async def ainvoke(messages):
            held.append((schema.__name__, pool.pool.checkedout()))
            return await original(messages)

        runner.ainvoke = ainvoke
        return runner

    model.with_structured_output = observed
    events = []
    async with async_sessionmaker(pool, expire_on_commit=False)() as request_session:
        # 与真实请求一致：鉴权依赖已经在请求级 session 上开启事务
        await request_session.get(User, user.id)
        assert pool.pool.checkedout() == 1
        async for item in ChatService(request_session).stream_answer(
            conversation.id, QUESTION, current_user=user
        ):
            events.append(item)
    assert {name for name, _ in held} == {
        "InitialPlan", "ReflectionDecision", "Draft", "Report",
    }  # fmt: skip
    assert [count for _, count in held] == [0] * len(held)

    names = [e["event"] for e in events]
    assert names[0] == "message_start" and names[-1] == "message_end"
    order = [names.index(n) for n in ("citations", "draft", "verify_result", "token")]
    assert order == sorted(order)
    saved = await messages_of(db, conversation)
    assert [role for role, _ in saved] == ["user", "assistant"]
    assert "七天" in saved[1][1]


@needs_db
@pytest.mark.asyncio
async def test_rejected_draft_is_not_saved_and_errors_hide_details(
    db, pool, monkeypatch
):
    await add_document(db, contents=["设备借用最长七天。"])
    user, conversation = await add_user(db)
    scripted(monkeypatch, Draft=draft("设备借用最长九天"), Report=report(False))

    async def ask():
        async with async_sessionmaker(pool, expire_on_commit=False)() as session:
            stream = ChatService(session).stream_answer(
                conversation.id, QUESTION, current_user=user
            )
            return [e async for e in stream]

    events = await ask()
    assert any(e["event"] == "draft" and "九天" in e["data"]["text"] for e in events)
    assert (await messages_of(db, conversation))[-1] == ("assistant", REFUSAL_ANSWER)
    async with db() as session:
        saved = await ConversationRepository(session).list_messages(
            conversation.id, ["*"]
        )
    assert [MessageRead.from_orm(m).refused for m in saved] == [False, True]

    # 模型读完没有写出结论，提示用户补充条件，不说成“核验未通过”
    scripted(monkeypatch, Draft=dict(statements=[]))
    events = await ask()
    [check] = [e["data"] for e in events if e["event"] == "verify_result"]
    assert check["replacement_answer"] == NOT_FOUND_ANSWER and check["reason"] is None
    assert events[-1]["data"]["intent"] == "insufficient_evidence"
    assert (await messages_of(db, conversation))[-1] == ("assistant", NOT_FOUND_ANSWER)

    scripted(monkeypatch, Draft=RuntimeError("https://内部地址 key=sk-secret"))
    last = (await ask())[-1]
    assert last["event"] == "error" and "secret" not in str(last)
    scripted(monkeypatch, Report=TimeoutError())
    last = (await ask())[-1]
    assert last["data"]["code"] == "verification_unavailable"


@needs_db
@pytest.mark.asyncio
async def test_repeated_question_reuses_answer_until_documents_change(
    db, pool, monkeypatch
):
    """普通检索也能复用答案。策略不同，或资料有增减、换版时重新回答。"""

    class Memory(dict):
        async def lookup(self, _, scope):
            return self.get(tuple(scope))

        async def save(self, *, question, answer, citations, permission_scope, **_):
            self[tuple(permission_scope)] = chat_service.CachedAnswer(
                answer, citations, question
            )

    memory = Memory()
    monkeypatch.setattr(settings, "semantic_cache_enabled", True)
    monkeypatch.setattr(chat_service, "get_semantic_cache", lambda: memory)
    await add_document(db, contents=["设备借用最长七天。"])
    scripted(monkeypatch)

    async def ask(mode):
        user, conversation = await add_user(db)
        token = strategy.set(mode)
        try:
            async with async_sessionmaker(pool, expire_on_commit=False)() as session:
                stream = ChatService(session).stream_answer(
                    conversation.id, "设备借用最长多久", current_user=user
                )
                events = [e async for e in stream]
        finally:
            strategy.reset(token)
        assert events[-1]["event"] == "message_end" and not events[-1]["data"]["refused"]
        return events[0]["data"]["cache_hit"]

    assert [await ask(m) for m in ("hybrid", "hybrid", "graph")] == [False, True, False]
    await add_document(db, "新制度.md", contents=["设备借用最长五天。"])
    assert await ask("hybrid") is False


@needs_db
@pytest.mark.asyncio
async def test_stop_cancels_model_and_records_trace(db, pool, monkeypatch):
    """用户停止生成：模型调用被取消，且这次请求仍写入审计记录。"""
    await add_document(db, contents=["设备借用最长七天。"])
    user, conversation = await add_user(db)
    model = scripted(monkeypatch)
    started, cancelled = asyncio.Event(), asyncio.Event()
    structured = model.with_structured_output

    def slow(schema, **kwargs):
        runner = structured(schema, **kwargs)
        if schema.__name__ == "Draft":

            async def ainvoke(_):
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    # 关闭 HTTP 连接需要等待。若清理被再次取消，连接不会断开，
                    # 模型会继续生成并计费
                    await asyncio.sleep(0.05)
                    cancelled.set()

            runner.ainvoke = ainvoke
        return runner

    model.with_structured_output = slow

    async def request():
        async with async_sessionmaker(pool, expire_on_commit=False)() as session:
            stream = chat_route.stream_chat(
                user=user,
                _quota=None,
                conversation_id=conversation.id,
                payload=ChatRequest(question=QUESTION, mode="agent"),
                session=session,
            )
            async with aclosing(stream):
                async for _ in stream:
                    pass

    # Starlette 在客户端断开时取消整个 anyio 任务组，之后的每次等待都会再次被取消
    async with anyio.create_task_group() as group:
        group.start_soon(request)
        with anyio.fail_after(10):
            await started.wait()
        group.cancel_scope.cancel()
    await asyncio.wait_for(cancelled.wait(), 2)
    assert pool.pool.checkedout() == 0
    async with db() as session:
        trace = await session.scalar(
            select(QueryTrace).where(QueryTrace.user_id == user.id)
        )
    assert trace.payload["status"] == "interrupted"
    assert [role for role, _ in await messages_of(db, conversation)] == ["user"]


@needs_db
@pytest.mark.asyncio
async def test_tokens_do_not_query_permissions_every_time(db, pool, monkeypatch):
    """正文分段合并复核，但撤权后仍会中断。"""
    user, conversation = await add_user(db)
    allowed, checks = True, 0

    async def still_allowed(*_):
        nonlocal checks
        checks += 1
        return allowed

    async def stream_answer(self, *_, **__):
        nonlocal allowed
        yield dict(event="message_start", data=dict(cache_hit=False))
        for _ in range(200):
            yield dict(event="token", data=dict(delta="字"))
        allowed = False
        await asyncio.sleep(chat_route._RECHECK_SECONDS)
        yield dict(event="token", data=dict(delta="机密"))

    monkeypatch.setattr(chat_route, "still_allowed", still_allowed)
    monkeypatch.setattr(ChatService, "stream_answer", stream_answer)
    async with async_sessionmaker(pool, expire_on_commit=False)() as session:
        stream = chat_route.stream_chat(
            user=user,
            _quota=None,
            conversation_id=conversation.id,
            payload=ChatRequest(question=QUESTION),
            session=session,
        )
        events = [e async for e in stream]
    assert checks <= 4
    assert events[-1].data["code"] == "revoked"
    assert "机密" not in str([e.data for e in events])


# ---------- 限定文档 ----------


@needs_db
@pytest.mark.asyncio
async def test_doc_filter_reaches_documents_outside_global_top(db, pool):
    """目标文档在全库排名靠后时，仍能按标题限定取到，且不越权。"""
    for i in range(20):
        await add_document(db, f"通用{i}.md", contents=["设备借用 设备借用 期限说明"])
    await add_document(db, "分部细则_100%.md", contents=["借用须登记，逾期按日计费。"])
    secret = ["借用机密条款。"]
    await add_document(db, "分部细则机密.md", contents=secret, permission_tags=["hr"])

    async def search(doc_filter, tags=("ops",)):
        out = await tools.run_hybrid_search(
            "设备借用期限", list(tags), doc_filter=doc_filter
        )
        return out, {c.document_name for c in out.chunks}

    _, names = await search(None)
    assert "分部细则_100%.md" not in names
    out, names = await search("分部细则")
    assert out.chunks[0].document_name == "分部细则_100%.md"
    assert "分部细则机密.md" not in names and len(names) > 1
    assert "1 份文档" in out.observation
    assert "分部细则机密.md" in (await search("分部细则", ["hr"]))[1]
    # 没有同名文档时退回全库检索，通配符按字面匹配
    out, names = await search("%不存在%")
    assert names and "已改为全库检索" in out.observation


# ---------- 列表与登录 ----------


@needs_db
@pytest.mark.asyncio
async def test_document_list_query_count_is_constant(db, pool):
    from tests.test_documents_db import add_task

    user, _ = await add_user(db)

    async def count(expected):
        statements = []
        listener = lambda *args: statements.append(args[2])  # noqa: E731
        event.listen(pool.sync_engine, "before_cursor_execute", listener)
        try:
            async with async_sessionmaker(pool, expire_on_commit=False)() as session:
                page = await documents_route.list_documents(
                    user, session, page=1, page_size=50,
                    status=None, q=None, file_format=None,
                )  # fmt: skip
        finally:
            event.remove(pool.sync_engine, "before_cursor_execute", listener)
        assert len(page.items) == expected
        return len(statements), page

    first = await add_document(db, "a.md")
    await add_task(db, first, age=60, status="failed")
    latest = await add_task(db, first)
    one, page = await count(1)
    assert page.items[0].latest_task.id == latest.id
    for i in range(12):
        await add_document(db, f"{i}.md")
    many, _ = await count(13)
    assert many == one


@needs_db
@pytest.mark.asyncio
async def test_login_checks_hash_for_unknown_and_disabled_users(db, monkeypatch):
    from app.core.security import hash_password
    from app.services import auth_service

    password = "correct-password"
    name = f"login-{uuid4().hex[:10]}"
    async with db() as session:
        for suffix, status in (("on", "active"), ("off", "disabled")):
            session.add(
                User(
                    username=name + suffix,
                    password_hash=hash_password(password),
                    display_name="x",
                    status=status,
                )
            )
        await session.commit()
    calls = []
    original = auth_service.verify_password
    monkeypatch.setattr(
        auth_service,
        "verify_password",
        lambda *args: calls.append(1) or original(*args),
    )
    async with db() as session:
        service = AuthService(session)
        assert (await service.authenticate(name + "on", password)).username
        assert await service.authenticate(name + "on", "wrong") is None
        assert await service.authenticate(name + "off", password) is None
        assert await service.authenticate(name + "missing", password) is None
    assert len(calls) == 4


# ---------- 评测中断 ----------


@needs_db
@needs_redis
@pytest.mark.asyncio
async def test_interrupted_runs_are_reclaimed(db, pool, redis):
    old = datetime.now(timezone.utc) - timedelta(minutes=10)

    def experiment(**fields):
        details = dict(status="running", rows=[1], summary={}, **fields)
        return Experiment(details=details, created_at=old)

    dead, alive, finished = experiment(), experiment(), experiment()
    finished.details = {**finished.details, "status": "completed"}
    fresh = Experiment(details=dict(status="running"))
    run = EvaluationRun(
        name="x", dataset_name="seed", dataset_size=1, status="running", created_at=old
    )
    async with db() as session:
        session.add_all([dead, alive, finished, fresh, run])
        await session.commit()
    async with run_liveness.keep_alive(alive.id):
        await asyncio.sleep(0.05)
        await run_liveness.reclaim_interrupted_runs()
        assert await get_redis().ttl(run_liveness._key(alive.id)) > 60
    assert not await get_redis().exists(run_liveness._key(alive.id))
    async with db() as session:
        status = {
            key: (await session.get(Experiment, row.id)).details
            for key, row in dict(d=dead, a=alive, f=finished, n=fresh).items()
        }
        saved = await session.get(EvaluationRun, run.id)
    assert {k: v["status"] for k, v in status.items()} == dict(
        d="failed", a="running", f="completed", n="running"
    )
    assert status["d"]["rows"] == [1] and "中断" in status["d"]["error"]
    assert saved.status == "failed" and saved.finished_at


@pytest.mark.asyncio
async def test_generic_terms_follow_library_name(monkeypatch):
    from app.retrieval import generic

    class Session:
        async def scalar(self, _):
            return "海风物流·运营知识库"

    assert await generic.tenant_terms(Session()) == {"海风", "风物", "物流"}
    assert generic.is_year("2031") and not generic.is_year("2131x")


@needs_db
@pytest.mark.asyncio
async def test_greeting_with_capability_question_skips_retrieval(db, pool, monkeypatch):
    from app.services import chat_service

    user, conversation = await add_user(db, tags=("财务",))
    await add_document(db, "差旅制度.md", permission_tags=["财务"])
    await add_document(db, "研发手册.md", permission_tags=["研发"])

    def unexpected(*args, **kwargs):
        pytest.fail("助手介绍不应查询语义缓存或进入检索图")

    monkeypatch.setattr(ChatService, "_try_cache_lookup", unexpected)
    monkeypatch.setattr(chat_service, "get_rag_graph", unexpected)
    question = "你好，你能做什么"
    async with db() as session:
        events = [
            event
            async for event in ChatService(session).stream_answer(
                conversation.id, question, current_user=user
            )
        ]
    answer = "".join(e["data"]["delta"] for e in events if e["event"] == "token")
    assert events[-1]["event"] == "message_end" and not events[-1]["data"]["refused"]
    assert "你好" in answer and "差旅制度" in answer and "研发手册" not in answer
    assert not {"verify_result", "agent_step"} & {e["event"] for e in events}
    assert await messages_of(db, conversation) == [("user", question), ("assistant", answer)]

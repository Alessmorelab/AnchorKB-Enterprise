"""只用本地替身验证时间解析、缓存命中与写入。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.agent.routing import same_question
from app.core.config import settings
from app.core.scope import strategy
from app.services import chat_service as chat
from app.workflows.nodes.normalize_query import has_relative_year, resolve_years


def test_resolve_only_clear_comparisons():
    assert resolve_years("前年与去年的收入对比", 2030) == "2028年与2029年的收入对比"
    assert resolve_years("比较明年和后年", 2030) == "比较2031年和2032年"
    for q in ("当前年度预算", "税后年薪", "税前年薪与税后年薪"):
        assert not has_relative_year(q)
        assert resolve_years(q, 2030) == q
    for q in ("去年入职可以申请吗", "去年与去年", "假设去年与今年", "《去年与今年》"):
        assert resolve_years(q, 2030) == q


@pytest.mark.parametrize(
    ("question", "cached"),
    [
        ("2024年的支出", "2025年的支出"),
        ("10% 费率", "10 费率"),
        ("5 万元", "5 元"),
        ("A100 参数", "B100 参数"),
        ("去年用量", "去年用量"),
        ("公司前年营业额", "公司前年营业额"),
        ("费用明细", "二十元费用明细"),
        ("费用明细", "今年费用明细"),
        # 向量相似度均超过 0.92，答案却不同甚至相反
        ("休息日加班可以安排调休吗", "法定节假日加班可以安排调休吗"),
        ("临时董事会会议要提前多久通知", "董事会定期会议要提前多久通知"),
        ("公司允许把机密级数据发给外部吗", "公司允许把内部级数据发给外部吗"),
    ],
)
@pytest.mark.asyncio
async def test_similar_but_different_questions_miss(
    monkeypatch, question, cached
):
    monkeypatch.setattr(settings, "semantic_cache_enabled", True)
    embed = AsyncMock(return_value=[0.1])
    monkeypatch.setattr(chat.embedder, "embed_query", embed)
    cache = AsyncMock()
    cache.lookup.return_value = chat.CachedAnswer(
        "旧答案", [{"chunk_id": str(uuid4()), "quote": "原文"}], cached
    )
    monkeypatch.setattr(
        chat, "AsyncSessionLocal", lambda: pytest.fail("应在查库前排除")
    )
    monkeypatch.setattr(chat, "get_semantic_cache", lambda: cache)
    hit, embedding = await chat.ChatService(AsyncMock())._try_cache_lookup(
        question, ["rd"], ["rd"]
    )
    assert hit is None
    if has_relative_year(question):
        embed.assert_not_awaited()
        assert embedding is None
    else:
        assert embedding == [0.1]


@pytest.mark.asyncio
async def test_whitespace_match_still_checks_current_quotes(monkeypatch):
    monkeypatch.setattr(settings, "semantic_cache_enabled", True)
    monkeypatch.setattr(chat.embedder, "embed_query", AsyncMock(return_value=[0.1]))
    cid = uuid4()
    cached = chat.CachedAnswer(
        "答案", [{"chunk_id": str(cid), "quote": "原文"}], "A100 价格"
    )
    cache = AsyncMock()
    cache.lookup.return_value = cached
    monkeypatch.setattr(chat, "get_semantic_cache", lambda: cache)
    monkeypatch.setattr(chat, "AsyncSessionLocal", AsyncMock)
    repo = AsyncMock()
    repo.quotes_current.side_effect = [False, True]
    monkeypatch.setattr(chat, "DocumentChunkRepository", lambda _: repo)
    service = chat.ChatService(AsyncMock())
    for expected in (None, cached):
        result, _ = await service._try_cache_lookup("A100价格", ["rd"], ["范围"])
        assert result is expected
        repo.quotes_current.assert_awaited_with({cid: "原文"}, ["rd"])
        cache.lookup.assert_awaited_with([0.1], ["范围"])


def test_same_question_ignores_only_form():
    for other in ("请问年假有几天？", "你好，年假有几天呀", " 年假 有几天 ", "年假有几天。"):
        assert same_question("年假有几天", other)
    for other in ("病假有几天", "年假有几天可以顺延", "年假有几天吗"):
        assert not same_question("年假有几天", other)
    # 数字中的小数点不能当作标点忽略
    assert not same_question("费率1.5是多少", "费率15是多少")


@pytest.mark.asyncio
@pytest.mark.parametrize("verified", [None, False, True])
async def test_only_verified_answers_are_saved(monkeypatch, verified):
    monkeypatch.setattr(settings, "semantic_cache_enabled", True)
    monkeypatch.setattr(settings, "verify_answer_enabled", verified is not None)
    monkeypatch.setattr(chat, "AsyncSessionLocal", AsyncMock)
    monkeypatch.setattr(chat, "compute_user_permission_tags", lambda _: ["rd"])
    monkeypatch.setattr(chat, "load_context", AsyncMock(return_value={}))
    chunk = chat.RetrievedChunk(uuid4(), uuid4(), "制度", "原文", None, None, 1)
    graph = AsyncMock()
    graph.ainvoke.return_value = {"retrieved_chunks": [chunk]}
    monkeypatch.setattr(chat, "get_rag_graph", lambda: graph)
    cache = AsyncMock()
    monkeypatch.setattr(chat, "get_semantic_cache", lambda: cache)
    service = chat.ChatService(AsyncMock())
    monkeypatch.setattr(service, "get_conversation", AsyncMock())
    monkeypatch.setattr(service, "_cache_scope", AsyncMock(return_value=["范围"]))
    monkeypatch.setattr(
        service, "_try_cache_lookup", AsyncMock(return_value=(None, [0.1]))
    )

    async def persist(state, *args, **kwargs):
        state.update(user_message_id=uuid4(), assistant_message_id=uuid4())

    async def generate(state):
        if verified is not None:
            state["verdict"] = chat.VerifyResult(verified, "检查结果")
        yield "回答[1]。"

    monkeypatch.setattr(service, "_persist_user_message", persist)
    monkeypatch.setattr(service, "_persist_assistant_message", persist)
    monkeypatch.setattr(chat, "stream_generate", generate)
    token = strategy.set("agent")
    try:
        stream = service.stream_answer(
            uuid4(), "差旅怎么申请", current_user=SimpleNamespace(id=uuid4())
        )
        events = [event async for event in stream]
    finally:
        strategy.reset(token)
    assert events[-1]["event"] == "message_end"
    assert cache.save.await_count == int(bool(verified))
    if verified:
        assert cache.save.await_args.kwargs["permission_scope"] == ["范围"]

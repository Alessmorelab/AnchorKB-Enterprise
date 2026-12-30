"""合成的工具召回序列，不依赖模型与数据库。"""

from uuid import UUID

import pytest
from tests.conftest import needs_db

from app.agent.coverage import reserve_hits
from app.retrieval.vector_retriever import RetrievedChunk


def hit(n: int) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=UUID(int=n),
        document_id=UUID(int=1),
        document_name="示例",
        content=str(n),
        page_no=None,
        section_path=None,
        score=1 / n,
    )


@pytest.mark.parametrize("limit", [10, 36])
def test_keep_independent_tool_hit_at_same_budget(limit):
    ranked = [hit(i) for i in range(1, 42)]
    first, tail, last = (str(ranked[i].chunk_id) for i in (0, limit - 1, -1))
    groups = [[first], [last], [tail]]
    assert reserve_hits(ranked, groups, limit) == ranked[: limit - 2] + [
        ranked[limit - 1],
        ranked[-1],
    ]


def test_second_hit_and_overlapping_groups_need_no_extra_slots():
    a, b, c, _ = ranked = [hit(i) for i in range(1, 5)]
    first, second, _, last = [str(h.chunk_id) for h in ranked]
    groups = [[last, second], [first, second], [last, second]]
    assert reserve_hits(ranked, groups, 3) == [a, b, c]
    assert reserve_hits(ranked, [[last]], 2) == [a, b]
    assert reserve_hits(ranked, [[last], [second]], 2) == [a, b]


def test_ignore_missing_ids_and_deduplicate_before_trimming():
    a, b, c = [hit(i) for i in range(1, 4)]
    ranked = [a, a, b, c]
    groups = [["absent"], ["missing", str(c.chunk_id)]]
    assert reserve_hits(ranked, groups, 0) == []
    assert reserve_hits(ranked, groups, 1) == [a]
    assert reserve_hits(ranked, groups, 2) == [a, c]
    assert reserve_hits(ranked, groups, 4) == [a, b, c]


def test_goal_winners_are_filtered_and_keep_whole_question_score():
    from dataclasses import replace
    from app.workflows.nodes.rerank import _cover_goals, _balance_by_groups

    a, b, c, d, excluded = [replace(hit(n), rerank_score=1 / n) for n in range(1, 6)]
    ranked = _cover_goals(
        [a, b, c, d],
        [
            [replace(excluded, rerank_score=0.99), replace(d, rerank_score=0.91)],
            [replace(d, rerank_score=0.84)],
            [replace(c, rerank_score=0.01)],
        ],
    )
    assert ranked == [a, d, b, c]
    assert ranked[1] is d
    assert _cover_goals([a, b], [[d]]) == [a, b]
    ids = [str(x.chunk_id) for x in (a, b, c, d)]
    assert _balance_by_groups([a, b, c, d], [ids[:2], ids[:2], ids[2:]], 2) == [a, c]


@pytest.mark.asyncio
async def test_tool_repeats_do_not_exhaust_next_round(monkeypatch):
    from app.agent.engine import reflect_agent_context
    from tests.test_agent import reflect_state, use

    call = dict(tool="hybrid_search", query="借用")
    previous = dict(action="tool_call", status="done", tool_args=call, **call)
    use(
        monkeypatch,
        ReflectionDecision=[
            dict(
                action="tool_calls", tool_calls=[call, dict(**call, doc_filter="新规")]
            ),
            dict(action="tool_calls", tool_calls=[call]),
            dict(action="tool_calls", tool_calls=[call]),
        ],
    )
    state = reflect_state(agent_steps=[previous])
    out = await reflect_agent_context(state)
    assert [c["doc_filter"] for c in out["pending_tool_calls"]] == ["新规"]
    out = await reflect_agent_context(state)
    assert out["context_sufficient"] and not out["agent_steps"][-1]["sufficient"]
    previous["status"] = "error"
    out = await reflect_agent_context(state)
    assert out["pending_tool_calls"][0]["query"] == "借用"


def test_relative_years_preserve_explicit_reference_and_quoted_titles():
    from app.workflows.nodes.normalize_query import resolve_years

    assert resolve_years("去年与今年", 2031) == "2030年与2031年"
    for q in ("假设今年是旺季", "以2023年为准的去年", "《明年计划》"):
        assert resolve_years(q, 2031) == q


@pytest.mark.asyncio
async def test_verification_reuses_text_without_sharing_evidence(monkeypatch):
    import json
    from app.core.scope import strategy
    from app.llm.answer_verifier import AnswerVerifier
    from tests.test_answer_checks import chunk, report, scripted

    calls = scripted(monkeypatch, Report=report(count=3))
    token = strategy.set("agent")
    try:
        result = await AnswerVerifier().verify(
            "办理要求",
            "先申请[1]。后取件[1]。需签名[2]。",
            [chunk("原文甲"), chunk("原文乙")],
        )
    finally:
        strategy.reset(token)
    assert result.verified
    payload = json.loads(calls[0][1])
    assert calls[0][1].count("原文甲") == 1
    assert [c["evidence"] for c in payload["claims"]] == [["1"], ["1"], ["2"]]
    assert set(payload["sources"]) == {"1", "2"}


@pytest.mark.asyncio
async def test_optional_goal_timeout_keeps_primary_results(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from importlib import import_module

    from app.core.config import settings
    from app.retrieval import evidence

    mod = import_module("app.workflows.nodes.rerank")
    original = [hit(1), hit(2)]
    calls = []

    async def rank(q, candidates):
        calls.append(q)
        if q != "整题":
            await asyncio.Event().wait()
        return candidates

    async def keep(candidates, state):
        return candidates

    monkeypatch.setattr(settings, "rerank_enabled", True)
    monkeypatch.setattr(settings, "local_mode", False)
    monkeypatch.setattr(mod, "get_reranker", lambda: SimpleNamespace(rerank=rank))
    monkeypatch.setattr(mod, "expand_evidence", keep)
    monkeypatch.setattr(evidence, "refine", keep)
    state = dict(
        query="整题", sub_goals=["甲", "乙", "乙", "整题"], retrieved_chunks=original
    )
    for timeout, expected in [(0, ["整题"]), (0.02, ["整题", "甲", "乙"])]:
        calls.clear()
        monkeypatch.setattr(settings, "agent_goal_rerank_timeout", timeout)
        out = await asyncio.wait_for(mod.rerank(state), 1)
        assert out["retrieved_chunks"] == original
        assert calls == expected


@pytest.mark.asyncio
async def test_only_successful_calculation_without_gaps_can_skip_reflection(
    monkeypatch,
):
    from app.agent.engine import reflect_agent_context
    from app.core.config import settings
    from tests.test_agent import reflect_state, use

    monkeypatch.setattr(settings, "agent_max_rounds", 3)
    model = use(monkeypatch, ReflectionDecision={"action": "proceed"})
    state = reflect_state(
        evidence_pool={str(hit(1).chunk_id): hit(1)},
        retrieval_round=1,
        agent_steps=[dict(round=2, action="calculate", status="done")],
    )
    assert (await reflect_agent_context(state))["context_sufficient"]
    assert not model.calls
    await reflect_agent_context(dict(state, missing_goals=["确认档位"]))
    state["agent_steps"][0]["status"] = "error"
    await reflect_agent_context(state)
    assert len(model.calls) == 2


def test_unavailable_data_is_not_a_positive_answer():
    from app.workflows.nodes.generate import Draft, Statement, render_draft
    from app.llm.prompts import REFUSAL_ANSWER

    def render(*texts):
        return render_draft(
            Draft(statements=[Statement(text=t, sources=[1]) for t in texts]), 1
        )

    gap = "依据现有原文，无法提供所问数据"
    rule = "商户无法提供凭证时，应联系主管"
    assert render(gap, gap) == REFUSAL_ANSWER
    assert render(rule) != REFUSAL_ANSWER
    assert render(gap, rule) != REFUSAL_ANSWER
    for text in (
        "提供的资料中没有提及公司是否设有托儿所",
        "现有文档未明确规定托育补贴",
    ):
        assert render(text) == REFUSAL_ANSWER
    assert render("申请材料未提供发票的，不予报销") != REFUSAL_ANSWER
    # 与其他结论并列时保留说明，但不把看过的片段全列为出处
    draft = Draft(
        statements=[
            Statement(text="托育假每年两天", sources=[1, 2]),
            Statement(text="资料中没有提到托育补贴", sources=[1, 2, 3]),
        ]
    )
    assert render_draft(draft, 3) == (
        "托育假每年两天[1][2]。\n\n资料中没有提到托育补贴[1]。"
    )


@needs_db
@pytest.mark.asyncio
async def test_branch_evidence_requires_authorized_same_clause(db):
    from app.retrieval.evidence import _branch_evidence
    from tests.test_documents_db import add_document
    from app.db.models import KnowledgeFact
    from sqlalchemy import update

    await add_document(db, contents=["经停临海。其他城市设有办事处。"])
    await add_document(
        db,
        "布局.md",
        contents=["公司在江城、临海、白山设有办事处。"],
        permission_tags=["人事"],
    )
    async with db() as session:
        question = "临海办事处的员工可以报销吗？"
        assert await _branch_evidence(session, question, []) is None
        found = await _branch_evidence(session, question, ["人事"])
        assert found and found.document_name == "布局.md"
        await session.execute(
            update(KnowledgeFact)
            .where(KnowledgeFact.chunk_id == found.chunk_id)
            .values(state="pending")
        )
        assert await _branch_evidence(session, question, ["人事"]) is None


@needs_db
@pytest.mark.asyncio
async def test_procedure_evidence_only_supplements_visible_internal_documents(db):
    from app.retrieval.evidence import _procedure_evidence
    from tests.test_documents_db import add_document

    await add_document(db, "数据法规.md", contents=["外发申请经审批后办理。"])
    await add_document(
        db,
        "数据外发流程.md",
        contents=["外发申请须经安全组审批。"],
        permission_tags=["研发"],
    )
    async with db() as session:
        internal = "按内部流程，外发申请如何审批？"
        question = "法规如何规定？" + internal
        assert not await _procedure_evidence(session, internal, ["研发"])
        assert not await _procedure_evidence(session, question, [])
        hit = await _procedure_evidence(session, question, ["研发"])
        assert hit and hit.document_name == "数据外发流程.md"

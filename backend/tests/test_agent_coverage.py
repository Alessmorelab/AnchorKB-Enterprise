"""合成的工具召回序列，不依赖模型与数据库。"""

from uuid import UUID

import pytest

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

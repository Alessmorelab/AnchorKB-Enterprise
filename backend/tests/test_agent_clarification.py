"""规划时缺少必要输入才追问；不调用模型、检索或数据库。"""

from asyncio import Queue
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.agent import engine
from app.core.config import settings
from app.core.scope import step_sink, strategy
from app.workflows.graph import get_rag_graph
from tests.test_agent import use


def clarification(kind="subject"):
    return dict(
        complexity="simple",
        clarification=kind,
        thought="不能把这段模型文字直接当成追问",
        sub_goals=[],
        tool_calls=[],
    )


@pytest.mark.parametrize(
    "change",
    [
        {"clarification": None},
        {"clarification": "任意模型回复"},
        {"sub_goals": ["查制度"]},
        {"tool_calls": [{"tool": "hybrid_search", "query": "制度"}]},
        {"tool_calls": [{"tool": "invalid", "query": ""}]},
        {
            "clarification": None,
            "sub_goals": ["查制度"],
            "tool_calls": [{"tool": "invalid"}],
        },
    ],
)
def test_clarification_and_retrieval_are_exclusive(change):
    with pytest.raises(ValidationError):
        engine.InitialPlan.model_validate(clarification() | change)


@pytest.mark.asyncio
async def test_forced_planning_skips_shortcut_and_ends_before_retrieval(monkeypatch):
    monkeypatch.setattr(settings, "local_mode", False)
    monkeypatch.setattr(settings, "agent_loop_enabled", True)
    model = use(monkeypatch, InitialPlan=clarification("comparison"))
    dispatch = AsyncMock(side_effect=AssertionError("追问不应执行工具"))
    monkeypatch.setattr(engine, "_dispatch_tool", dispatch)
    queue = Queue()
    sink = step_sink.set(queue)
    mode = strategy.set("agent")
    try:
        output = await get_rag_graph().ainvoke(
            {"question": "这两项呢？", "force_plan": True, "permissions": ["研发"]}
        )
    finally:
        strategy.reset(mode)
        step_sink.reset(sink)
    assert [name for name, _ in model.calls] == ["InitialPlan"]
    assert output["clarification"] == "你想比较哪些对象？请列出要对比的项目或方案。"
    assert not output.get("refused") and not output.get("retrieved_chunks")
    assert not output.get("agent_steps") and queue.empty()
    assert "不能把这段" not in str(output)
    assert output["permissions"] == ["研发"]
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_short_lookup_and_followup_round_do_not_pay_for_another_plan(monkeypatch):
    model = use(monkeypatch)
    state = {"question": "设备借用期限？"}
    output = await engine.plan_agent_step(state)
    assert output["pending_tool_calls"][0]["tool"] == "hybrid_search"
    await engine.plan_agent_step({**state, **output, "force_plan": True})
    assert not model.calls


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [TimeoutError(), None, clarification("unknown")])
async def test_planner_failure_falls_back_to_search_not_clarification(
    monkeypatch, error
):
    use(monkeypatch, InitialPlan=error)
    question = "这件事怎么处理？"
    output = await engine.plan_agent_step({"question": question, "force_plan": True})
    assert "clarification" not in output
    [call] = output["pending_tool_calls"]
    assert (call["tool"], call["query"]) == ("hybrid_search", question)


@pytest.mark.asyncio
async def test_searchable_subgoal_follows_existing_contract(monkeypatch):
    use(
        monkeypatch,
        InitialPlan=dict(
            complexity="simple",
            sub_goals=["查借用规则"],
            tool_calls=[dict(tool="hybrid_search", query="借用规则")],
        ),
    )
    output = await engine.plan_agent_step(
        {"question": "我能借吗？", "force_plan": True}
    )
    assert "clarification" not in output
    assert output["pending_tool_calls"][0]["query"] == "借用规则"

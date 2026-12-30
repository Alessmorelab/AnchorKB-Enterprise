"""Agent 编排：故障与“没有资料”的区分、模型输出容错、提示词不含评测答案。"""

import ast
import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.agent import engine, tools
from app.agent.engine import InitialPlan, ReflectionDecision
from app.core.config import settings
from app.core.exceptions import (
    GenerationUnavailableError,
    RetrievalUnavailableError,
    VerificationUnavailableError,
)
from app.core.scope import search_docs, step_sink, strategy
from app.evaluation.dataset import DATASETS_DIR, load_dataset
from app.ingestion import embedder
from app.ingestion.local import LocalEmbeddings
from app.llm import answer_verifier
from app.llm.prompts import REFUSAL_ANSWER
from app.retrieval import hybrid_retriever
from app.retrieval.vector_retriever import RetrievedChunk
from app.workflows.nodes import generate

APP = Path(engine.__file__).resolve().parents[1]


def chunk(content="设备借用最长七天。", *, name="制度.md", **fields):
    return RetrievedChunk(
        **{
            "chunk_id": uuid4(),
            "document_id": uuid4(),
            "document_name": name,
            "content": content,
            "page_no": None,
            "section_path": None,
            "score": 0.5,
            "vector_score": 0.5,
            **fields,
        }
    )


class Model:
    """按输出类型返回预设结果，值为异常时抛出。"""

    def __init__(self, **outputs):
        self.outputs, self.calls = outputs, []

    def with_structured_output(self, schema, **_):
        async def ainvoke(messages):
            self.calls.append((schema.__name__, messages))
            value = self.outputs[schema.__name__]
            if isinstance(value, list):
                value = value.pop(0)
            if isinstance(value, Exception):
                raise value
            return schema.model_validate(value)

        return SimpleNamespace(ainvoke=ainvoke)


def use(monkeypatch, **outputs):
    model = Model(**outputs)
    for module in (engine, generate, answer_verifier):
        monkeypatch.setattr(module, "get_chat_model", lambda: model)
    return model


@pytest.fixture(autouse=True)
def fast_retry(monkeypatch):
    async def instant(_):
        return None

    monkeypatch.setattr(engine.asyncio, "sleep", instant)
    embedder._query_cache.clear()


# ---------- 模型输出容错 ----------


def test_long_text_is_clipped_and_bad_calls_dropped():
    decision = ReflectionDecision.model_validate(
        dict(
            thought="长" * 900,
            reason="长" * 900,
            action="tool_calls",
            tool_calls=[
                dict(tool="hybrid_search", query="问" * 900, reason="长" * 900),
                dict(tool="不存在的工具", query="x"),
                dict(tool="calculate", query="1 + 1"),
                dict(tool="wiki_lookup", query=""),
            ],
        )
    )
    assert (len(decision.thought), len(decision.reason)) == (220, 140)
    assert [c.tool for c in decision.tool_calls] == ["hybrid_search", "calculate"]
    assert len(decision.tool_calls[0].query) == 240
    plan = InitialPlan.model_validate(
        dict(
            complexity="simple",
            sub_goals=list("一二三四五六"),
            tool_calls=[dict(tool="hybrid_search", query=str(i)) for i in range(6)],
        )
    )
    assert (len(plan.sub_goals), len(plan.tool_calls)) == (4, 3)


# ---------- 工具故障 ----------


async def run_tools(monkeypatch, behaviours, state=None):
    async def dispatch(call, _):
        outcome = behaviours[call["tool"]]
        outcome = outcome.pop(0) if isinstance(outcome, list) else outcome
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(engine, "_dispatch_tool", dispatch)
    calls = [dict(tool=t, query="借用期限", reason="") for t in behaviours]
    return await engine.execute_agent_tools(
        dict(question="借用期限", pending_tool_calls=calls, **(state or {}))
    )


def result(tool, chunks=(), **fields):
    return tools.ToolExecutionResult(
        tool=tool, query="q", reason="", chunks=list(chunks), observation="", **fields
    )


@pytest.mark.asyncio
async def test_tool_failure_is_visible_and_does_not_hide_other_results(monkeypatch):
    out = await run_tools(
        monkeypatch,
        {
            "hybrid_search": result("hybrid_search", [chunk()]),
            "graph_traverse": ConnectionError("db down"),
        },
    )
    assert out["tool_outage"] and len(out["evidence_pool"]) == 1
    assert [s["status"] for s in out["agent_steps"]] == ["done", "error"]
    assert "不代表没有相关内容" in out["agent_steps"][1]["observation"]
    assert "graph_traverse" in out["tool_feedback"][0]


@pytest.mark.asyncio
async def test_transient_failure_retried(monkeypatch):
    out = await run_tools(
        monkeypatch,
        {"wiki_lookup": [ConnectionError(), result("wiki_lookup", [chunk()])]},
    )
    assert not out["tool_outage"] and out["agent_steps"][0]["status"] == "done"


@pytest.mark.asyncio
async def test_invalid_expression_reported_without_outage():
    out = await engine.execute_agent_tools(
        dict(
            question="合计",
            pending_tool_calls=[dict(tool="calculate", query="三百元 + 5")],
        )
    )
    assert not out["tool_outage"] and out["agent_steps"][0]["status"] == "error"
    digest = engine._format_evidence_digest({}, [], feedback=out["tool_feedback"])
    assert "参数无效" in digest and "三百元" in digest


def reflect_state(**fields):
    return dict(
        question="对比两项制度的借用期限和审批人",
        sub_goals=["期限", "审批人"],
        agent_complexity="multi_hop",
        **fields,
    )


@pytest.mark.asyncio
async def test_outage_never_becomes_refusal(monkeypatch):
    refuse = dict(action="refuse", thought="没有资料", reason="未覆盖")
    model = use(monkeypatch, ReflectionDecision=refuse)
    # 一条证据都没有且检索异常：报服务不可用
    with pytest.raises(RetrievalUnavailableError):
        await engine.reflect_agent_context(
            reflect_state(evidence_pool={}, tool_outage=True)
        )
    c = chunk()
    pool = {str(c.chunk_id): c}
    out = await engine.reflect_agent_context(
        reflect_state(
            evidence_pool=pool, tool_outage=True, tool_feedback=["[异常] wiki_lookup"]
        )
    )
    assert not out["agent_force_refuse"] and not out["agent_steps"][-1]["sufficient"]
    assert "[异常] wiki_lookup" in model.calls[-1][1][1].content
    # 找到了相关原文时，只看摘要的反思器不能直接拒答，交给看全文的生成与核验
    out = await engine.reflect_agent_context(reflect_state(evidence_pool=pool))
    step = out["agent_steps"][-1]
    assert out["context_sufficient"] and not out["agent_force_refuse"]
    assert step["action"] == "proceed" and not step["sufficient"]
    assert "未覆盖" in step["reason"]
    # 检索正常却一无所获，才能提前拒答
    out = await engine.reflect_agent_context(reflect_state(evidence_pool={}))
    assert out["agent_force_refuse"]


@pytest.mark.asyncio
async def test_reflector_failure_does_not_claim_coverage(monkeypatch):
    use(monkeypatch, ReflectionDecision=TimeoutError())
    c = chunk()
    out = await engine.reflect_agent_context(
        reflect_state(evidence_pool={str(c.chunk_id): c})
    )
    step = out["agent_steps"][-1]
    assert out["context_sufficient"] and step["sufficient"] is False
    assert "未做覆盖检查" in step["observation"]


# ---------- 检索 ----------


def fake_routes(monkeypatch, **routes):
    seen = {}

    def make(name):
        class Route:
            def __init__(self, session):
                pass

            async def search(self, query, top_k, *, permission_tags):
                seen[name] = search_docs.get()
                if isinstance(routes[name], Exception):
                    raise routes[name]
                return routes[name]

        return Route

    for name in ("vector", "keyword", "title", "graph"):
        monkeypatch.setattr(
            hybrid_retriever, f"{name.capitalize()}Retriever", make(name)
        )
    return seen


@pytest.mark.asyncio
async def test_retriever_separates_outage_from_no_match(monkeypatch):
    async def search(**kwargs):
        return await hybrid_retriever.HybridRetriever().search(
            "q", recall_top_k=5, final_top_k=5, **kwargs
        )

    token = strategy.set("agent")
    try:
        none = dict(vector=[], keyword=[], title=[], graph=[])
        fake_routes(monkeypatch, **none)
        assert await search() == []
        fake_routes(monkeypatch, **{**none, "vector": TimeoutError()})
        with pytest.raises(RetrievalUnavailableError):
            await search()
        hit = chunk()
        seen = fake_routes(
            monkeypatch, **{**none, "vector": TimeoutError(), "keyword": [hit]}
        )
        assert [c.chunk_id for c in await search(document_ids=["d"])] == [hit.chunk_id]
        assert set(map(tuple, seen.values())) == {("d",)}
        assert search_docs.get() is None
    finally:
        strategy.reset(token)


@pytest.mark.asyncio
async def test_query_embedded_once(monkeypatch):
    calls = []

    class Counting(LocalEmbeddings):
        async def aembed_query(self, text):
            calls.append(text)
            return self.embed_query(text)

    monkeypatch.setattr(embedder, "get_embeddings", Counting)
    assert await embedder.embed_query("年假") == await embedder.embed_query("年假")
    for i in range(embedder._QUERY_CACHE_SIZE + 5):
        await embedder.embed_query(str(i))
    assert calls.count("年假") == 1
    assert len(embedder._query_cache) == embedder._QUERY_CACHE_SIZE


# ---------- 生成与核验 ----------


def draft(text):
    return dict(statements=[dict(text=text, sources=[1])])


def report(ok):
    return dict(checks=[dict(index=1, supported=ok, reason="数字不符")], missing=[])


async def generate_with_events(state):
    queue = asyncio.Queue()
    token = step_sink.set(queue)
    try:
        return await generate.verified_draft(state), [
            queue.get_nowait() for _ in range(queue.qsize())
        ]
    finally:
        step_sink.reset(token)


def answer_state():
    return dict(
        question="设备能借几天",
        retrieved_chunks=[chunk()],
        agent_steps=[dict(round=1)],
    )


@pytest.mark.asyncio
async def test_draft_sent_before_verification_and_replaced(monkeypatch):
    use(
        monkeypatch,
        Draft=[draft("最长九天"), draft("最长七天")],
        Report=[report(False), report(True)],
    )
    (text, verdict), events = await generate_with_events(answer_state())
    assert verdict.verified and "七天" in text
    assert [e["event"] for e in events] == [
        "draft", "agent_step", "draft", "agent_step",
    ]  # fmt: skip
    assert "九天" in events[0]["data"]["text"] and events[2]["data"]["text"] == text

    monkeypatch.setattr(settings, "stream_draft_enabled", False)
    use(monkeypatch, Draft=draft("最长七天"), Report=report(True))
    _, events = await generate_with_events(answer_state())
    assert [e["event"] for e in events] == ["agent_step"]


@pytest.mark.asyncio
async def test_unsupported_answer_refused_but_outage_is_an_error(monkeypatch):
    use(monkeypatch, Draft=draft("最长九天"), Report=report(False))
    (text, verdict), _ = await generate_with_events(answer_state())
    assert text == REFUSAL_ANSWER and not verdict.verified
    use(monkeypatch, Draft=draft("最长七天"), Report=TimeoutError())
    with pytest.raises(VerificationUnavailableError):
        await generate_with_events(answer_state())


@pytest.mark.asyncio
async def test_unusable_model_output_is_not_reported_as_missing_evidence(monkeypatch):
    """模型输出无法解析是服务问题，不能告诉用户“知识库里没有”。"""
    broken = ValueError("No generations found in stream.")
    use(monkeypatch, Draft=broken)
    with pytest.raises(GenerationUnavailableError):
        await generate_with_events(answer_state())
    # 偶发一次可以恢复
    use(monkeypatch, Draft=[broken, draft("最长七天")], Report=report(True))
    (text, _), _ = await generate_with_events(answer_state())
    assert "七天" in text

    # 核验器输出不完整时重试核验本身，不改写已经写好的回答
    partial = dict(checks=[dict(index=2, supported=True, reason="")], missing=[])
    use(monkeypatch, Draft=draft("最长七天"), Report=[partial, report(True)])
    (text, verdict), events = await generate_with_events(answer_state())
    assert verdict.verified and [e["event"] for e in events].count("draft") == 1
    use(monkeypatch, Draft=draft("最长七天"), Report=partial)
    with pytest.raises(VerificationUnavailableError):
        await generate_with_events(answer_state())

    # 模型明确返回空结论才是没有依据
    use(monkeypatch, Draft=dict(statements=[]))
    (text, _), _ = await generate_with_events(answer_state())
    assert text == REFUSAL_ANSWER


# ---------- 提示词不得包含评测题的内容 ----------


def prompt_text():
    """agent、模型、生成和检索代码中的全部字符串常量，不含文档字符串。"""
    parts = []
    for folder in ("agent", "llm", "workflows", "retrieval"):
        for path in (APP / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            docs = {
                id(n.body[0].value)
                for n in ast.walk(tree)
                if isinstance(
                    n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                )
                and n.body
                and isinstance(n.body[0], ast.Expr)
            }
            parts += [
                n.value
                for n in ast.walk(tree)
                if isinstance(n, ast.Constant)
                and isinstance(n.value, str)
                and id(n) not in docs
            ]
    return "\n".join(parts)


def leaked(prompts, text):
    """评测文本中的非整百数字，以及连续 6 个汉字，是否出现在提示词里。"""
    plain = prompts.replace(",", "")
    numbers = {n.strip(".").replace(",", "") for n in re.findall(r"\d[\d,.]*\d", text)}
    found = {
        n
        for n in numbers
        if len(n.replace(".", "")) >= 3
        and len(n.replace(".", "").strip("0")) >= 2
        and not re.fullmatch(r"(?:19|20)\d\d", n)
        and re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.])", plain)
    }
    for run in re.findall(r"[一-鿿]{6,}", text):
        found |= {
            run[i : i + 6] for i in range(len(run) - 5) if run[i : i + 6] in prompts
        }
    return found


# 通用词组，与题目内容无关
ALLOWED = {"知识库未覆盖", "知识库中没有", "中华人民共和", "华人民共和国"}


def test_prompts_do_not_contain_evaluation_answers():
    prompts = prompt_text()
    assert "语义反思器" in prompts
    names = [p.stem for p in DATASETS_DIR.glob("*.jsonl")]
    assert len(names) >= 6
    hits = {}
    for name in names:
        for case in load_dataset(name):
            found = (
                leaked(prompts, f"{case.question}\n{case.expected_answer}") - ALLOWED
            )
            if found:
                hits[case.case_id] = found
    assert hits == {}


def test_leak_check_catches_previous_examples():
    case = next(c for c in load_dataset("agent_hard") if c.case_id == "ah_002")
    text = f"{case.question}\n{case.expected_answer}"
    assert leaked("旗舰版刊例价 1,280,000 元", text)
    assert leaked("如 `1280000 * 0.7`", text)

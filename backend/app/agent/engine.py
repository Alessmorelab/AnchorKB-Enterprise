"""企业级 Agentic RAG 编排引擎。

核心能力：
1. 结构化任务规划（InitialPlan）：按复杂度拆解 1~4 个可验证子目标，生成首轮并发工具调用；
2. 4 工具并发执行 + 跨轮增量证据池：永不覆盖前轮检索到的高价值片段；
3. 语义级反思器（ReflectionDecision）：基于真实文档标题、片段摘要与工具笔记逐项检查子目标覆盖度，
   决定继续补充检索/调用计算器、进入精排生成，或确认知识库未覆盖并提前拒答；
4. 实时步骤流式回调：通过 `step_sink` ContextVar 在每一步完成时即时向前端推送 SSE 事件。
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.agent.tools import (
    ToolExecutionResult,
    merge_evidence_pool,
    run_calculate,
    run_global_summary,
    run_graph_traverse,
    run_hybrid_search,
    run_wiki_lookup,
)
from app.core.config import settings
from app.core.logging import get_logger
from app.core.metrics import stage
from app.core.scope import step_sink
from app.llm.models import get_chat_model
from app.retrieval.vector_retriever import RetrievedChunk
from app.workflows.rag_state import RAGState

logger = get_logger(__name__)

ToolName = Literal[
    "hybrid_search",
    "graph_traverse",
    "wiki_lookup",
    "calculate",
    "global_summary",
]

_ANALYTICAL_RE = re.compile(
    r"对比|比较|分别|计算|同比|环比|增长率|费用率|变化|差额|冲突|变更|调整|影响|上下游|依赖|以及|同时|并且|哪些层级|哪个团队|负责.*(?:事故|复盘|系统|审批)|折后|实付|每年.*折旧|归属.*股|如果.*(?:还|又|且|再)"
)

_FAST_PATH_BLOCK_RE = re.compile(
    r"和|与|及|、|对比|比较|分别|以及|同时|如果|假如|计算|多少.*多少|谁.*谁|哪.*哪|团队|依赖|冲突|变更|折旧|折扣|审批|分红|经审计|全年"
)


class ToolCallSpec(BaseModel):
    tool: ToolName = Field(
        description="工具名称：hybrid_search / graph_traverse / wiki_lookup / calculate / global_summary"
    )
    query: str = Field(
        min_length=1,
        max_length=240,
        description="检索词、实体名、Wiki 主题，或 calculate 的纯四则数学表达式",
    )
    doc_filter: str | None = Field(
        default=None,
        max_length=80,
        description="仅 hybrid_search 可选：按文档标题关键词优先过滤（如 2025年度财务决算 / 劳动合同法）",
    )
    reason: str = Field(
        min_length=1,
        max_length=120,
        description="一句话说明调用该工具的目的（中文）",
    )


class InitialPlan(BaseModel):
    complexity: Literal["simple", "multi_hop", "analytical"] = Field(
        description="问题复杂度：simple 单点直查 / multi_hop 跨文档多跳 / analytical 对比或数值分析"
    )
    thought: str = Field(
        min_length=1,
        max_length=200,
        description="一句话分析问题意图与检索策略（中文）",
    )
    sub_goals: list[str] = Field(
        min_length=1,
        max_length=4,
        description="拆解后的 1~4 个具体可验证子目标",
    )
    tool_calls: list[ToolCallSpec] = Field(
        min_length=1,
        max_length=3,
        description="首轮并发执行的 1~3 个工具调用；首轮通常不调用 calculate（先查数据）",
    )


class ReflectionDecision(BaseModel):
    thought: str = Field(
        min_length=1,
        max_length=220,
        description="一句话评估当前证据池对各子目标的覆盖情况（中文）",
    )
    action: Literal["proceed", "tool_calls", "refuse"] = Field(
        description="proceed=证据已覆盖全部子目标进入精排生成；tool_calls=补充调用工具（含补查缺失子目标或用 calculate 精确计算）；refuse=确认知识库完全不覆盖该主题"
    )
    covered_goals: list[str] = Field(
        default_factory=list,
        description="已找到明确证据的子目标列表",
    )
    missing_goals: list[str] = Field(
        default_factory=list,
        description="仍缺少证据或待计算的子目标列表",
    )
    tool_calls: list[ToolCallSpec] = Field(
        default_factory=list,
        max_length=3,
        description="当 action=tool_calls 时给出的 1~3 个补充工具调用",
    )
    reason: str = Field(
        min_length=1,
        max_length=140,
        description="决策简述（中文）",
    )


_PLAN_SYSTEM = """你是企业级知识库 AI Agent 的任务规划器（Planner）。
请分析用户问题，将其拆解为清晰的可验证子目标，并规划第 1 轮要并发调用的工具（1~3 个）：

可用工具：
1. hybrid_search(query, doc_filter?)：混合检索（向量+全文+标题+图谱），适合查企业制度、财报表格、法律法规、SOP、架构与事故复盘。如问题涉及特定文档可传 doc_filter（文档标题关键词，不确定则留空）。
2. graph_traverse(query=实体名)：遍历知识图谱 1~2 跳关系，适合查系统上下游依赖、团队归属、负责人、制度关联。
3. wiki_lookup(query=主题/实体名)：查阅已编译 Wiki 词条并自动检测是否存在待审批冲突/最新变更通知（如组织架构调整、维护团队变更）。
4. calculate(query=纯数学表达式)：精确数值计算器（只支持数字和 +-*/() 等运算符）。首轮若尚未拿到原文数字，不要猜测数字，先用 hybrid_search 查原文。
5. global_summary(query=宏观主题)：GraphRAG 全局社区摘要（Global Search），当问题要求「通盘总结/汇总全公司所有制度/梳理全部合规红线或核心体系」等宏观跨库综述时调用，可跨多文档与知识社区采集代表证据。

规划原则：
- 单点简单问题：complexity="simple"，1 个子目标，1 次 hybrid_search（若涉及团队/变更/依赖可顺带加 1 次 wiki_lookup 或 graph_traverse）。
- 复合多问/跨文档问题：complexity="multi_hop"，把每个子问题拆成独立子目标，并用多个并行的 hybrid_search 分别检索，避免把不相关主题混在一条 query 里互相干扰。
- 当问题同时涉及「国家法律法规」与「公司内部流程/制度/SOP」（例如劳动合同法条款 + 公司离职/入职/报销申请流程），必须拆成 2 个并行 hybrid_search，分别检索法律原文与公司内部 SOP/制度（必要时用 doc_filter 区分）。
- 无论是否调用 graph_traverse 或 wiki_lookup，首轮工具调用中应始终至少包含 1 次 hybrid_search，确保原始文档完整正文与表格进入证据池。
- 财务对比/占比/折旧/股权/赔偿金等计算类问题：complexity="analytical"，首轮先并发检索所需原始数值，留待下一轮反思阶段调用 calculate 精确计算。"""

_REFLECT_SYSTEM = """你是企业级知识库 AI Agent 的语义反思器（Reflector）。
你会看到用户原问题、已拆解的子目标、当前证据池中检索到的文档标题与原文摘要，以及前序工具笔记。
请严格基于真实内容判断：

1. **隐式桥接多跳（关键能力）**：如果问题需要「先从文档 A 找出中间实体/团队/系统/金额档位，再去查文档 B」（例如：先查出某系统的维护团队是「云杉团队」，再去查「云杉团队」相关的 P1 事故复盘或整改要求；或先查出旗舰版刊例价 1,280,000 元，再去查折扣审批红线并计算折后价），一旦你在首轮证据里发现了新的中间实体、人名、系统名或具体数字，而对应后续子目标尚未查到原文，**必须**输出 action="tool_calls"，用新发现的中间实体词发起精准 `hybrid_search` / `graph_traverse`！
2. **精确数值计算**：如果问题明确要求计算具体数值（折后实付价、年折旧额、同比/环比差额、费用率变化、归属股数、赔偿金额等），且证据池已经拿到所需原始参数、但工具笔记里还没有对应的 `[沙箱计算]` 结果，**必须**输出 action="tool_calls" 调用 `calculate`，query 必须是纯数学表达式（如 `1280000 * 0.7` 或 `(2400 * (1 - 0.05)) / 4`），严禁包含中文单位或文字。
3. **证据充分立即放行**：如果所有子目标都已有明确原文证据（且所需计算均已完成），立即输出 action="proceed"，避免无意义的重复检索。
4. **严格时间/范围陷阱识别（防幻觉）**：仔细核对问题要求的**年份/期间/主体/状态**（如「2026 年全年经审计利润」「海外子公司」「2026 年度分红方案」）。如果证据池里只有近似但范围不符的材料（如只有 2026 半年报、管理层业绩指引或 2025 年数据），绝不能张冠李戴，直接输出 action="refuse"！
5. **工具参数约束**：`wiki_lookup` 和 `graph_traverse` 只能传实体或主题名称，严禁传入 `.md`/`.pdf` 文件名。"""


def emit_live_step(step: dict) -> None:
    """将步骤实时推送到当前请求的 SSE 队列（如未开启流式则静默跳过）。"""
    sink = step_sink.get()
    if sink is not None:
        try:
            sink.put_nowait(dict(step))
        except Exception:
            logger.debug("step_sink 推送跳过", exc_info=True)


def _rank_pool_chunks(pool: dict[str, RetrievedChunk]) -> list[RetrievedChunk]:
    return sorted(
        pool.values(),
        key=lambda c: (
            c.rerank_score if c.rerank_score is not None else -1.0,
            c.vector_score if c.vector_score is not None else -1.0,
            c.rrf_score if c.rrf_score is not None else c.score,
        ),
        reverse=True,
    )


def _format_evidence_digest(
    pool: dict[str, RetrievedChunk],
    tool_notes: list[str],
    *,
    max_chunks: int = 10,
) -> str:
    ranked = _rank_pool_chunks(pool)[:max_chunks]
    lines: list[str] = []
    if tool_notes:
        lines.append("【工具观测与计算记录】")
        for note in tool_notes[-8:]:
            lines.append(f"- {note}")
    lines.append(f"【当前证据池 Top {len(ranked)}（共 {len(pool)} 条去重片段）】")
    for idx, chunk in enumerate(ranked, 1):
        meta: list[str] = []
        if chunk.page_no:
            meta.append(f"P{chunk.page_no}")
        if chunk.vector_score is not None:
            meta.append(f"vec={chunk.vector_score:.2f}")
        if chunk.graph_path:
            meta.append(f"graph={chunk.graph_path[:60]}")
        header = f"[{idx}] {chunk.document_name}" + (
            f" ({', '.join(meta)})" if meta else ""
        )
        snippet = re.sub(r"\s+", " ", chunk.content).strip()[:380]
        lines.append(f"{header}：{snippet}")
    return "\n".join(lines)


async def plan_agent_step(state: RAGState) -> RAGState:
    """Round 1 调用结构化 Planner 拆解任务；Round 2+ 透传 Reflector 规划好的待执行工具。"""
    steps = list(state.get("agent_steps", []))
    question = state.get("query") or state["question"]

    # Round 2+：Reflector 已在 observe_context 填好 pending_tool_calls，直接进入 retrieve
    if state.get("agent_plan_done"):
        return {"agent_steps": steps}

    # 简单短单问快路径：跳过首轮 Planner LLM，直接发起混合检索压低延迟（若首轮证据不足仍会进 Reflector 补救）
    if (
        len(question) <= 22
        and question.count("？") + question.count("?") <= 1
        and not _ANALYTICAL_RE.search(question)
        and not _FAST_PATH_BLOCK_RE.search(question)
    ):
        calls = [
            {
                "tool": "hybrid_search",
                "query": question,
                "doc_filter": None,
                "reason": "单点短问句快路径直检",
            }
        ]
        step = {
            "round": 1,
            "action": "plan",
            "tool": "planner",
            "thought": "识别为单点直查短问句，启用低延迟直检快路径",
            "reason": "跳过多余规划耗时，直接混合检索并由反思器兜底",
            "route": "original",
            "query": question,
            "sub_goals": [question],
            "observation": f"hybrid_search({question[:24]})",
            "duration_ms": 0,
            "status": "done",
        }
        steps.append(step)
        emit_live_step(step)
        return {
            "agent_steps": steps,
            "agent_plan_done": True,
            "agent_complexity": "simple",
            "sub_goals": [question],
            "pending_tool_calls": calls,
            "route": "original",
            "multi_queries": None,
            "evidence_pool": dict(state.get("evidence_pool") or {}),
            "tool_chunk_groups": list(state.get("tool_chunk_groups") or []),
            "tool_notes": list(state.get("tool_notes") or []),
        }

    t0 = time.perf_counter()
    try:
        model = get_chat_model().with_structured_output(
            InitialPlan, method="function_calling"
        )
        plan: InitialPlan = await model.ainvoke(
            [
                SystemMessage(content=_PLAN_SYSTEM),
                HumanMessage(content=f"用户问题：{question}"),
            ]
        )
        stage("agent_plan", t0)
    except Exception:
        logger.warning("agent planner 异常，回退单路混合检索", exc_info=True)
        stage("agent_plan", t0, error=True)
        plan = InitialPlan(
            complexity="simple",
            thought="直接执行企业知识库混合检索",
            sub_goals=[question],
            tool_calls=[
                ToolCallSpec(
                    tool="hybrid_search",
                    query=question,
                    reason="首轮混合检索核心依据",
                )
            ],
        )

    duration_ms = int((time.perf_counter() - t0) * 1000)
    calls = [c.model_dump() for c in plan.tool_calls[:3]]
    route = "multi_query" if len(calls) > 1 else "original"
    step = {
        "round": 1,
        "action": "plan",
        "tool": "planner",
        "thought": plan.thought,
        "reason": f"识别为 {plan.complexity} 任务，拆解 {len(plan.sub_goals)} 个子目标并调度 {len(calls)} 个工具",
        "route": route,
        "query": question,
        "sub_goals": list(plan.sub_goals),
        "observation": " → ".join(
            f"{c['tool']}({c['query'][:24]})" for c in calls
        ),
        "duration_ms": duration_ms,
        "status": "done",
    }
    steps.append(step)
    emit_live_step(step)

    return {
        "agent_steps": steps,
        "agent_plan_done": True,
        "agent_complexity": plan.complexity,
        "sub_goals": list(plan.sub_goals),
        "pending_tool_calls": calls,
        "route": route,
        "multi_queries": [c["query"] for c in calls if c["tool"] == "hybrid_search"]
        or None,
        "evidence_pool": dict(state.get("evidence_pool") or {}),
        "tool_chunk_groups": list(state.get("tool_chunk_groups") or []),
        "tool_notes": list(state.get("tool_notes") or []),
    }


async def _dispatch_tool(
    call: dict,
    permissions: list[str] | None,
) -> ToolExecutionResult:
    tool = call.get("tool", "hybrid_search")
    query = str(call.get("query") or "").strip()
    reason = str(call.get("reason") or "").strip()
    doc_filter = call.get("doc_filter")
    if tool == "graph_traverse":
        return await run_graph_traverse(query, permissions, reason=reason)
    if tool == "wiki_lookup":
        return await run_wiki_lookup(query, permissions, reason=reason)
    if tool == "calculate":
        return await run_calculate(query, reason=reason)
    if tool == "global_summary":
        return await run_global_summary(query, permissions, reason=reason)
    return await run_hybrid_search(
        query, permissions, doc_filter=doc_filter, reason=reason
    )


async def execute_agent_tools(state: RAGState) -> RAGState:
    """并发执行本轮全部工具调用，增量并入跨轮证据池，并逐条推送执行轨迹。"""
    calls = list(state.get("pending_tool_calls") or [])
    question = state.get("query") or state["question"]
    permissions = state.get("permissions")
    if not calls:
        calls = [
            {
                "tool": "hybrid_search",
                "query": question,
                "reason": "兜底混合检索",
            }
        ]

    current_round = state.get("retrieval_round", 0) + 1
    results = await asyncio.gather(
        *(_dispatch_tool(call, permissions) for call in calls)
    )

    pool: dict[str, RetrievedChunk] = dict(state.get("evidence_pool") or {})
    groups: list[list[str]] = list(state.get("tool_chunk_groups") or [])
    notes: list[str] = list(state.get("tool_notes") or [])
    steps = list(state.get("agent_steps", []))

    for res in results:
        pool, newly_added = merge_evidence_pool(pool, res.chunks)
        if res.chunks:
            groups.append([str(c.chunk_id) for c in res.chunks[:6]])
        if res.note and res.note not in notes:
            notes.append(res.note)

        step_action = "calculate" if res.tool == "calculate" else "tool_call"
        step = {
            "round": current_round,
            "action": step_action,
            "tool": res.tool,
            "tool_args": (
                {"query": res.query, "doc_filter": res.doc_filter}
                if res.doc_filter
                else {"query": res.query}
            ),
            "reason": res.reason,
            "route": state.get("route", "original"),
            "query": res.query,
            "observation": res.observation,
            "retrieved_count": len(res.chunks),
            "new_chunks": newly_added,
            "pool_size": len(pool),
            "top_score": res.top_score,
            "duration_ms": res.duration_ms,
            "status": "done",
        }
        steps.append(step)
        emit_live_step(step)

    ranked_pool = _rank_pool_chunks(pool)
    return {
        "evidence_pool": pool,
        "tool_chunk_groups": groups,
        "tool_notes": notes,
        "retrieved_chunks": ranked_pool[:36],
        "agent_steps": steps,
        "pending_tool_calls": [],
    }


async def reflect_agent_context(state: RAGState) -> RAGState:
    """语义反思器：基于证据池实际摘要检查所有子目标是否覆盖，决定继续调工具/精排/拒答。"""
    current_round = state.get("retrieval_round", 0) + 1
    pool: dict[str, RetrievedChunk] = dict(state.get("evidence_pool") or {})
    sub_goals: list[str] = list(state.get("sub_goals") or [state["question"]])
    tool_notes: list[str] = list(state.get("tool_notes") or [])
    steps = list(state.get("agent_steps", []))
    question = state.get("query") or state["question"]
    ranked = _rank_pool_chunks(pool)
    top_score = (
        round(ranked[0].vector_score, 4)
        if ranked and ranked[0].vector_score is not None
        else None
    )

    # 1. 已达最大轮次：直接汇总进入精排，不再多耗一次 LLM
    if current_round >= settings.agent_max_rounds:
        step = {
            "round": current_round,
            "action": "proceed",
            "tool": "reflector",
            "thought": f"已完成 {current_round} 轮多工具采集，证据池累计 {len(pool)} 条去重片段",
            "reason": "达到最大推理轮次，进入跨轮统一精排与核验生成",
            "route": state.get("route", "original"),
            "query": question,
            "retrieved_count": len(pool),
            "pool_size": len(pool),
            "top_score": top_score,
            "sufficient": bool(pool),
            "duration_ms": 0,
            "status": "done",
        }
        steps.append(step)
        emit_live_step(step)
        return {
            "agent_steps": steps,
            "retrieval_round": current_round,
            "context_sufficient": True,
            "agent_force_refuse": False,
        }

    # 2. 简单单跳快路径：首轮已高置信度命中且无分析/计算/冲突意图，直接放行以压低延迟
    complexity = state.get("agent_complexity", "simple")
    if (
        current_round == 1
        and complexity == "simple"
        and len(sub_goals) <= 1
        and len(pool) >= 2
        and top_score is not None
        and top_score >= 0.72
        and not _ANALYTICAL_RE.search(question)
    ):
        step = {
            "round": current_round,
            "action": "proceed",
            "tool": "reflector",
            "thought": f"单跳问题首轮高置信命中（Top 相似度 {top_score:.2f}，证据池 {len(pool)} 条）",
            "reason": "证据充分，快速进入精排与逐句核验生成",
            "route": state.get("route", "original"),
            "query": question,
            "retrieved_count": len(pool),
            "pool_size": len(pool),
            "top_score": top_score,
            "sufficient": True,
            "duration_ms": 0,
            "status": "done",
        }
        steps.append(step)
        emit_live_step(step)
        return {
            "agent_steps": steps,
            "retrieval_round": current_round,
            "context_sufficient": True,
            "agent_force_refuse": False,
        }

    # 3. 语义级 LLM Reflector：逐子目标审查真实证据摘要
    t0 = time.perf_counter()
    digest = _format_evidence_digest(pool, tool_notes)
    payload = {
        "question": question,
        "round": current_round,
        "max_rounds": settings.agent_max_rounds,
        "sub_goals": sub_goals,
        "evidence_digest": digest,
    }
    try:
        model = get_chat_model().with_structured_output(
            ReflectionDecision, method="function_calling"
        )
        decision: ReflectionDecision = await model.ainvoke(
            [
                SystemMessage(content=_REFLECT_SYSTEM),
                HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
            ]
        )
        stage("agent_reflect", t0)
    except Exception:
        logger.warning("agent reflector 异常，降级 proceed", exc_info=True)
        stage("agent_reflect", t0, error=True)
        decision = ReflectionDecision(
            thought="反思器调用异常，直接使用当前证据池进入精排",
            action="proceed",
            covered_goals=sub_goals,
            missing_goals=[],
            tool_calls=[],
            reason="反思器降级放行",
        )

    duration_ms = int((time.perf_counter() - t0) * 1000)

    if decision.action == "refuse":
        step = {
            "round": current_round,
            "action": "refuse",
            "tool": "reflector",
            "thought": decision.thought,
            "reason": decision.reason,
            "route": state.get("route", "original"),
            "query": question,
            "retrieved_count": len(pool),
            "pool_size": len(pool),
            "top_score": top_score,
            "sufficient": False,
            "duration_ms": duration_ms,
            "status": "done",
        }
        steps.append(step)
        emit_live_step(step)
        return {
            "agent_steps": steps,
            "retrieval_round": current_round,
            "context_sufficient": False,
            "agent_force_refuse": True,
        }

    next_calls = [c.model_dump() for c in decision.tool_calls[:3]]
    if decision.action == "tool_calls" and next_calls:
        obs_parts: list[str] = []
        if decision.covered_goals:
            obs_parts.append(f"已覆盖 {len(decision.covered_goals)}/{len(sub_goals)}")
        if decision.missing_goals:
            obs_parts.append("待补齐：" + "、".join(decision.missing_goals[:2]))
        step = {
            "round": current_round,
            "action": "reflect",
            "tool": "reflector",
            "thought": decision.thought,
            "reason": decision.reason,
            "route": state.get("route", "original"),
            "query": "；".join(c["query"] for c in next_calls),
            "observation": " | ".join(obs_parts) if obs_parts else f"调度 {len(next_calls)} 个补充工具",
            "retrieved_count": len(pool),
            "pool_size": len(pool),
            "top_score": top_score,
            "sufficient": False,
            "duration_ms": duration_ms,
            "status": "done",
        }
        steps.append(step)
        emit_live_step(step)
        return {
            "agent_steps": steps,
            "retrieval_round": current_round,
            "context_sufficient": False,
            "agent_force_refuse": False,
            "pending_tool_calls": next_calls,
        }

    step = {
        "round": current_round,
        "action": "proceed",
        "tool": "reflector",
        "thought": decision.thought,
        "reason": decision.reason,
        "route": state.get("route", "original"),
        "query": question,
        "observation": f"子目标已全部覆盖（证据池 {len(pool)} 条），进入统一精排",
        "retrieved_count": len(pool),
        "pool_size": len(pool),
        "top_score": top_score,
        "sufficient": True,
        "duration_ms": duration_ms,
        "status": "done",
    }
    steps.append(step)
    emit_live_step(step)
    return {
        "agent_steps": steps,
        "retrieval_round": current_round,
        "context_sufficient": True,
        "agent_force_refuse": False,
    }

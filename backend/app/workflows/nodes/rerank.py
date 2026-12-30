"""rerank：对召回的候选 chunk 做 query-chunk 成对打分精排。

为什么单独成节点而不是塞到 retrieve 内部：
- retrieve 负责"召回"（向量 + 关键词 + RRF 融合），rerank 负责"精排"，两步关注点不同
- rerank 调外部 API，失败可以独立降级（直接透传），不影响召回结果
- 通过 `RERANK_ENABLED` 开关，方便对比有/无精排时检索质量差异

数据流：retrieve 给出的 `recall_top_k` 条候选 → reranker 重新打分排序 → 截到
`retrieval_top_k` 条交给后续 generate。这样召回阶段宁滥勿缺，精排阶段宁缺勿滥。
"""

import asyncio
import re
import time
from dataclasses import replace
from app.core.config import settings
from app.core.metrics import stage
from app.llm.reranker import get_reranker
from app.retrieval.vector_retriever import RetrievedChunk
from app.workflows.rag_state import RAGState


def _top(chunks, limit: int | None = None):
    # 两跳路径应同时携带两端证据。如果其中一端被精排裁掉，不显示不完整的路径。
    top = chunks[: (limit or settings.retrieval_top_k)]
    paths = [c.graph_path for c in top if c.graph_hops == 2]
    return {
        "retrieved_chunks": [
            replace(
                c,
                graph_path=None,
                graph_hops=None,
                sources=tuple(s for s in c.sources if s != "graph"),
            )
            if c.graph_hops == 2 and paths.count(c.graph_path) < 2
            else c
            for c in top
        ]
    }


def _balance_by_groups(chunks, groups: list[list[str]], limit: int):
    """多子目标 Agent 检索：优先保证每个检索子目标至少有最优片段进入 Top 槽位，再按精排分补齐。"""
    if len(groups) <= 1 or not chunks:
        return chunks[:limit]
    by_id = {str(c.chunk_id): c for c in chunks}
    # 首位供 judge_context 判断整题相关性。重复或重叠组命中同一条时只占一个位置。
    picked = {chunks[0].chunk_id: chunks[0]}
    for group in groups:
        candidates = [by_id[cid] for cid in group if cid in by_id]
        if not candidates:
            continue
        best = max(
            candidates,
            key=lambda c: (
                c.rerank_score if c.rerank_score is not None else -1.0,
                c.vector_score if c.vector_score is not None else -1.0,
                c.rrf_score if c.rrf_score is not None else c.score,
            ),
        )
        if best.rerank_score is None or best.rerank_score >= max(
            0.18, settings.rerank_min_score * 0.65
        ):
            picked[best.chunk_id] = best
        if len(picked) >= min(limit, 4):
            break
    picked.update((c.chunk_id, c) for c in chunks)
    return list(picked.values())[:limit]


def _cover_goals(
    eligible: list[RetrievedChunk], rankings: list[list[RetrievedChunk]]
) -> list[RetrievedChunk]:
    """每个子问优先保留一条强命中。只调整顺序，不引入范围筛选已排除的内容。"""
    if not eligible or not rankings:
        return eligible
    by_id = {c.chunk_id: c for c in eligible}
    # 首位和精排分仍取自整题，不能用某个子问的高分放宽拒答阈值。
    picked = {eligible[0].chunk_id: eligible[0]}
    for ranking in rankings:
        for hit in ranking:
            if hit.rerank_score is None or hit.rerank_score < settings.rerank_min_score:
                break
            if hit.chunk_id in by_id:
                picked[hit.chunk_id] = by_id[hit.chunk_id]
                break
    picked.update(by_id)
    return list(picked.values())


async def _rank_goal(query: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """可选的子问排序不得阻塞整题排序。超时、服务降级均退回原顺序。"""
    started = time.perf_counter()
    try:
        async with asyncio.timeout(settings.agent_goal_rerank_timeout):
            hits = await get_reranker().rerank(query, chunks)
            if hits and hits[0].rerank_score is not None:
                stage("rerank_goal", started)
                return hits
    except TimeoutError:
        pass
    stage("rerank_goal", started, error=True)
    return []


async def rerank(state: RAGState) -> RAGState:
    chunks = state.get("retrieved_chunks", [])
    from app.core.scope import strategy

    sub_goals = state.get("sub_goals") or []
    groups = state.get("tool_chunk_groups") or []
    is_multi_agent = strategy.get() == "agent" and (
        len(sub_goals) > 1 or len(groups) > 1
    )
    target_k = (
        min(8, max(settings.retrieval_top_k, len(sub_goals) * 3))
        if is_multi_agent
        else settings.retrieval_top_k
    )

    if strategy.get() == "vector":
        return _top(chunks)
    if settings.local_mode:
        from app.ingestion.local import terms

        query = terms(state["query"]) - {
            "什么",
            "多少",
            "怎么",
            "如何",
            "哪些",
            "的是",
            "是否",
        }
        ranked = []
        for chunk in chunks:
            overlap = query & terms(
                chunk.content
                + " "
                + chunk.document_name
                + " "
                + (chunk.section_path or "")
                + " "
                + (chunk.graph_path or "")
                + " "
                + (chunk.wiki_summary or "")
            )
            if chunk.graph_path and chunk.graph_hops == 2:
                ranked.append(
                    replace(
                        chunk, rerank_score=max(0.65, len(overlap) / max(1, len(query)))
                    )
                )
            elif overlap:
                ranked.append(replace(chunk, rerank_score=len(overlap) / len(query)))
        ranked.sort(key=lambda item: item.rerank_score, reverse=True)
        return _top([c for c in ranked if c.rerank_score >= settings.rerank_min_score])
    if not settings.rerank_enabled or len(chunks) <= 1:
        return _top(
            _balance_by_groups(chunks, groups, target_k) if is_multi_agent else chunks,
            limit=target_k,
        )

    # 复合问题容易被某一个高频主题占满。与整题并发，复用同一批已授权候选。
    # 各子问独立打分，不把不同查询的分数直接相加。服务失败时仍按整题排序。
    goals = []
    if settings.agent_goal_rerank_timeout and is_multi_agent and len(sub_goals) > 1:
        for goal in sub_goals[:4]:
            goal = goal.strip()[:240]
            if goal and goal != state["query"] and goal not in goals:
                goals.append(goal)
    # 子问只重排一份受限候选集。保留各工具的代表，避免把所有全文重复提交多次。
    goal_chunks = chunks
    if goals and len(chunks) > 18:
        from app.agent.coverage import reserve_hits

        goal_chunks = reserve_hits(chunks, groups, 18)
    reranked, *per_goal = await asyncio.gather(
        get_reranker().rerank(state["query"], chunks),
        *(_rank_goal(goal, goal_chunks) for goal in goals),
    )
    from app.retrieval.evidence import refine

    if is_multi_agent:
        reranked = _balance_by_groups(reranked, groups, len(reranked))
    final_list = await refine(reranked, state)
    final_list = _cover_goals(final_list, per_goal)
    result = _top(final_list, limit=target_k)
    if strategy.get() in ("graph", "agent", "hybrid"):
        await expand_evidence(result["retrieved_chunks"], state)
    return result


async def expand_evidence(top, state):
    """保持前五排序不变，按权限补齐同页表格、邻段和跨文件证据。"""
    if not top:
        return
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import Document, DocumentChunk
    from app.db.repositories.chunk_repo import _permission_where, _published
    from app.ingestion.local import terms

    start = time.perf_counter()
    from app.core.scope import strategy

    is_agent = strategy.get() == "agent"
    keys = terms(state["question"])
    original = {h.chunk_id for h in top}
    docs = {h.document_id for h in top[: (6 if is_agent else 3)]}
    async with AsyncSessionLocal() as session:
        stmt = (
            select(DocumentChunk, Document.name)
            .join(Document)
            .where(
                Document.id.in_(docs),
                Document.status == "ready",
                _permission_where(state.get("permissions")),
                _published(),
            )
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
            .limit(500)
        )
        rows = (await session.execute(stmt)).all()
    anchors = [c for c, _ in rows if c.id in original]
    candidates = []
    entities = set(re.findall(r"[一-鿿]{2}团队", state["question"]))
    for c, name in rows:
        if c.id in original:
            continue
        nearby = any(
            c.document_id == a.document_id
            and (
                abs(c.chunk_index - a.chunk_index) == 1
                or (c.page_no and a.page_no == c.page_no)
            )
            for a in anchors
        )
        match = len(keys & terms(c.content))
        if not nearby and match < 2:
            continue
        owner_bonus = 10 if entities and all(t in c.content for t in entities) else 0
        candidates.append((match + 2 * nearby + owner_bonus, c, name))
    budget = (6400 if is_agent else 4800) - sum(len(c.content) for c in top)
    max_total = 14 if is_agent else 12
    for _, c, name in sorted(candidates, key=lambda x: -x[0]):
        if len(top) >= max_total:
            break
        if len(c.content) > budget:
            continue
        budget -= len(c.content)
        top.append(
            RetrievedChunk(
                chunk_id=c.id,
                document_id=c.document_id,
                document_name=name,
                content=c.content,
                page_no=c.page_no,
                section_path=c.section_path,
                score=0,
                sources=("context",),
            )
        )
    stage("expand", start, top[5:])

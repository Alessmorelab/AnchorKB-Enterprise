"""rerank：对召回的候选 chunk 做 query-chunk 成对打分精排。

为什么单独成节点而不是塞到 retrieve 内部：
- retrieve 负责"召回"（向量 + 关键词 + RRF 融合），rerank 负责"精排"，两步关注点不同
- rerank 调外部 API，失败可以独立降级（直接透传），不影响召回结果
- 通过 `RERANK_ENABLED` 开关，方便对比有/无精排时检索质量差异

数据流：retrieve 给出的 `recall_top_k` 条候选 → reranker 重新打分排序 → 截到
`retrieval_top_k` 条交给后续 generate。这样召回阶段宁滥勿缺，精排阶段宁缺勿滥。
"""

import re
from dataclasses import replace
from app.core.config import settings
from app.llm.reranker import get_reranker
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
    picked: list = []
    seen: set[str] = set()
    for group in groups:
        candidates = [by_id[cid] for cid in group if cid in by_id and cid not in seen]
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
            picked.append(best)
            seen.add(str(best.chunk_id))
        if len(picked) >= min(limit, 4):
            break
    for c in chunks:
        cid = str(c.chunk_id)
        if cid in seen:
            continue
        picked.append(c)
        seen.add(cid)
        if len(picked) >= limit:
            break
    if picked and chunks and str(picked[0].chunk_id) != str(chunks[0].chunk_id):
        top0_id = str(chunks[0].chunk_id)
        picked = [chunks[0]] + [c for c in picked if str(c.chunk_id) != top0_id]
    return picked[:limit]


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

    reranked = await get_reranker().rerank(state["query"], chunks)
    final_list = (
        _balance_by_groups(reranked, groups, target_k) if is_multi_agent else reranked
    )
    from app.retrieval.evidence import refine

    final_list = await refine(
        final_list
        if not is_multi_agent
        else [*final_list, *[c for c in reranked if c not in final_list]],
        state,
    )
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
    from app.retrieval.vector_retriever import RetrievedChunk
    from app.ingestion.local import terms
    from app.core.metrics import stage
    import time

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
    entities = set(re.findall(r"[一-鿿]{2}团队",state["question"]))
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

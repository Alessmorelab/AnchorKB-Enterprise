"""混合检索器：向量 + 中文全文 + 图谱与 Wiki 召回 + RRF 融合。

为什么用 RRF 而不是直接相加两路分数：
- 两路分数量纲完全不同（cosine sim ∈ [0,1] vs ts_rank ∈ [0,+∞)），加起来没有物理意义
- RRF 只看排名，不依赖分数尺度，是工业界混合检索事实标准
- 公式：score(d) = sum_i 1 / (k + rank_i(d))，rank 从 1 开始
- 常数 k（默认 60）越小越偏向高排名条目；越大越平滑

实现选择：在应用层用 dict 累加，而不是写一条 FULL OUTER JOIN 大 SQL，
应用层 dict 累加，RRF 融合过程在 Python 里可直接单步跟踪。
"""

import time
from app.core.scope import search_docs, strategy
from app.core.metrics import stage
from app.retrieval.title import TitleRetriever
from dataclasses import replace
import asyncio
from app.retrieval.graph import GraphRetriever
from uuid import UUID

from langsmith import traceable

from app.core.config import settings
from app.core.exceptions import RetrievalUnavailableError
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal
from app.retrieval.keyword_retriever import KeywordRetriever
from app.retrieval.vector_retriever import RetrievedChunk, VectorRetriever

logger = get_logger(__name__)


class HybridRetriever:
    """三路独立 session 并发召回。

    刻意不接收外部 session：
    - SQLAlchemy AsyncSession 不支持并发执行，两路 gather 共用一个 session 会
      把底层 asyncpg 连接搞成 InFailedSQLTransactionError，污染调用方事务
    - 检索过程纯只读，与调用方的写事务（落库 user / assistant 消息）天然解耦
    """

    @traceable(name="HybridRetriever.search", run_type="retriever")
    async def search(
        self,
        query: str,
        *,
        recall_top_k: int,
        final_top_k: int,
        permission_tags: list[str] | None = None,
        document_ids: list[UUID] | None = None,
    ) -> list[RetrievedChunk]:
        """多路并发召回 + RRF 融合 + 取 final Top-K。

        permission_tags：用户有效权限标签；None / 含 "*" 不限；其他按数组重叠 + 空标签公开
        document_ids：只在指定文档内召回，在权限过滤之上进一步收窄
        任一路异常都退化为另一路结果，避免一处抖动阻断整个问答。
        有路线异常且其余路线也没有命中时抛错：此时结果未知，不能当成没有相关内容。
        """
        routes = [("vector", VectorRetriever)]
        if strategy.get() != "vector":
            routes.extend([("keyword", KeywordRetriever), ("title", TitleRetriever)])
        if strategy.get() in ("graph", "agent"):
            routes.append(("graph", GraphRetriever))
        token = search_docs.set(document_ids)
        try:
            results = await asyncio.gather(
                *(
                    self._safe_search(cls, query, recall_top_k, name, permission_tags)
                    for name, cls in routes
                )
            )
        finally:
            search_docs.reset(token)
        if None in results and not any(results):
            raise RetrievalUnavailableError()
        hits = {name: rows or [] for (name, _), rows in zip(routes, results)}
        start = time.perf_counter()
        fused = rrf_fuse(
            vector_hits=hits["vector"],
            keyword_hits=hits.get("keyword", []),
            graph_hits=hits.get("graph", []),
            title_hits=hits.get("title", []),
            k=settings.rrf_k,
            top_k=final_top_k,
        )
        stage("rrf", start, fused)
        return fused

    @staticmethod
    async def _safe_search(
        retriever_cls: type[GraphRetriever]
        | type[VectorRetriever]
        | type[KeywordRetriever],
        query: str,
        top_k: int,
        label: str,
        permission_tags: list[str] | None,
    ) -> list[RetrievedChunk] | None:
        """返回 None 表示该路异常，空列表表示正常执行但没有命中。"""
        start = time.perf_counter()
        try:
            async with AsyncSessionLocal() as session:
                retriever = retriever_cls(session)
                rows = await retriever.search(
                    query, top_k, permission_tags=permission_tags
                )
            stage(label, start, rows)
            return rows
        except Exception:
            stage(label, start, error=True)
            logger.exception("hybrid retrieve %s 路异常", label)
            return None


def rrf_fuse(
    vector_hits: list[RetrievedChunk],
    keyword_hits: list[RetrievedChunk],
    *,
    title_hits: list[RetrievedChunk] | None = None,
    graph_hits: list[RetrievedChunk] | None = None,
    k: int,
    top_k: int,
) -> list[RetrievedChunk]:
    """RRF 融合：rank 从 1 开始，分数 = sum 1/(k + rank)。

    保留各路的 rank / score 与命中来源，便于前端调试面板展示。
    """
    by_id: dict[UUID, RetrievedChunk] = {}

    for rank, hit in enumerate(vector_hits, start=1):
        by_id[hit.chunk_id] = _with_vector(hit, rank=rank, k=k)

    for rank, hit in enumerate(keyword_hits, start=1):
        existing = by_id.get(hit.chunk_id)
        if existing is None:
            by_id[hit.chunk_id] = _with_keyword(hit, rank=rank, k=k, weight=0.9)
        else:
            # 同 chunk 跨两路命中：合并 sources / 累加加权 RRF 分数
            by_id[hit.chunk_id] = _merge_keyword_into(
                existing, hit, rank=rank, k=k, weight=0.9
            )

    for rank, hit in enumerate(title_hits or [], 1):
        old = by_id.get(hit.chunk_id)
        score = ((old.rrf_score or 0) if old else 0) + 0.35 / (k + rank)
        by_id[hit.chunk_id] = replace(
            old or hit,
            score=score,
            rrf_score=score,
            sources=(old.sources if old else ()) + ("title",),
        )
    for rank, hit in enumerate(graph_hits or [], 1):
        old = by_id.get(hit.chunk_id)
        score = ((old.rrf_score or 0) if old else 0) + 0.65 / (k + rank)
        by_id[hit.chunk_id] = replace(
            old or hit,
            score=score,
            rrf_score=score,
            sources=(old.sources if old else ()) + hit.sources,
            graph_path=hit.graph_path,
            graph_hops=hit.graph_hops,
            wiki_topic=hit.wiki_topic,
            wiki_summary=hit.wiki_summary,
        )

    fused = sorted(
        by_id.values(),
        key=lambda c: (c.rrf_score or 0.0, bool(c.graph_path)),
        reverse=True,
    )
    return fused[:top_k]


def _with_vector(hit: RetrievedChunk, *, rank: int, k: int) -> RetrievedChunk:
    rrf_score = 1.0 / (k + rank)
    return RetrievedChunk(
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        document_name=hit.document_name,
        content=hit.content,
        page_no=hit.page_no,
        section_path=hit.section_path,
        score=rrf_score,
        sources=("vector",),
        vector_rank=rank,
        vector_score=hit.vector_score,
        rrf_score=rrf_score,
    )


def _with_keyword(
    hit: RetrievedChunk, *, rank: int, k: int, weight: float = 1.0
) -> RetrievedChunk:
    rrf_score = weight / (k + rank)
    return RetrievedChunk(
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        document_name=hit.document_name,
        content=hit.content,
        page_no=hit.page_no,
        section_path=hit.section_path,
        score=rrf_score,
        sources=("keyword",),
        keyword_rank=rank,
        keyword_score=hit.keyword_score,
        rrf_score=rrf_score,
    )


def _merge_keyword_into(
    existing: RetrievedChunk,
    keyword_hit: RetrievedChunk,
    *,
    rank: int,
    k: int,
    weight: float = 1.0,
) -> RetrievedChunk:
    """existing 是已经只带 vector 信息的条目；把 keyword 路的 rank/score 叠加上来。"""
    new_rrf = (existing.rrf_score or 0.0) + weight / (k + rank)
    return RetrievedChunk(
        chunk_id=existing.chunk_id,
        document_id=existing.document_id,
        document_name=existing.document_name,
        content=existing.content,
        page_no=existing.page_no,
        section_path=existing.section_path,
        score=new_rrf,
        sources=("vector", "keyword"),
        vector_rank=existing.vector_rank,
        vector_score=existing.vector_score,
        keyword_rank=rank,
        keyword_score=keyword_hit.keyword_score,
        rrf_score=new_rrf,
    )

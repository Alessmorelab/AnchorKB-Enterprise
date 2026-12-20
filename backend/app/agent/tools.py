"""企业级 Agent 工具箱：全部工具均强制遵循 RBAC 权限标签与当前知识库隔离。

提供 4 个可并发执行的企业工具：
1. hybrid_search  — 混合检索（向量 + 中文全文 + 标题 + 图谱 RRF），支持文档名定向过滤
2. graph_traverse — 知识图谱 1~2 跳实体关系遍历（带实体别名归一）
3. wiki_lookup    — 已编译 Wiki 词条检索，并对有权限用户主动感知待审批冲突提案
4. calculate      — 纯 AST 安全沙箱数值计算器（杜绝 eval，覆盖财报同比/占比/RSU/赔偿金）
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, replace
import operator
import re
import time
from typing import Any

from sqlalchemy import func, or_, select

from app.core.config import settings
from app.core.logging import get_logger
from app.core.scope import access, base_id
from app.db.models import Alias, KnowledgeFact as Fact
from app.db.session import AsyncSessionLocal
from app.retrieval.graph import GraphRetriever, label as fact_label
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.vector_retriever import RetrievedChunk
from app.services.knowledge import visible
from app.services.permission_service import WILDCARD_PERMISSION_TAG

logger = get_logger(__name__)

_BIN_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}
_SAFE_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
}


@dataclass(frozen=True)
class ToolExecutionResult:
    tool: str
    query: str
    reason: str
    chunks: list[RetrievedChunk]
    observation: str
    note: str | None = None
    duration_ms: int = 0
    doc_filter: str | None = None
    top_score: float | None = None


def safe_calculate(expression: str) -> tuple[str, float]:
    """纯 AST 安全数值计算，仅允许常量与四则/幂/基础聚合运算。"""
    cleaned = (
        expression.strip()
        .replace(",", "")
        .replace("，", "")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("％", "%")
        .replace("（", "(")
        .replace("）", ")")
    )
    # 将百分数写法（如 65.6%）安全转换为 (65.6/100)
    cleaned = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", cleaned)
    if not cleaned or len(cleaned) > 160:
        raise ValueError("计算表达式为空或过长")

    tree = ast.parse(cleaned, mode="eval")
    nodes = list(ast.walk(tree))
    if len(nodes) > 80:
        raise ValueError("计算表达式过于复杂")

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            return float(_UNARY_OPS[type(node.op)](_eval(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 20:
                raise ValueError("指数绝对值超过安全上限 20")
            if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
                raise ValueError("除数不能为 0")
            return float(_BIN_OPS[type(node.op)](left, right))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _SAFE_FUNCS
            and not node.keywords
        ):
            args = [_eval(arg) for arg in node.args]
            if node.func.id == "round":
                if len(args) == 1:
                    return float(round(args[0]))
                if len(args) == 2:
                    return float(round(args[0], int(args[1])))
                raise ValueError("round 参数数量错误")
            return float(_SAFE_FUNCS[node.func.id](*args))
        raise ValueError(f"不支持的运算节点: {type(node).__name__}")

    value = _eval(tree)
    formatted = f"{value:,.4f}".rstrip("0").rstrip(".")
    return formatted, value


def merge_evidence_pool(
    pool: dict[str, RetrievedChunk],
    new_chunks: list[RetrievedChunk],
) -> tuple[dict[str, RetrievedChunk], int]:
    """增量合并多轮/多工具证据池：按 chunk_id 去重，永不丢弃前轮高价值证据。"""
    updated = dict(pool)
    added = 0
    for chunk in new_chunks:
        key = str(chunk.chunk_id)
        prev = updated.get(key)
        if prev is None:
            updated[key] = chunk
            added += 1
            continue
        merged_sources = tuple(dict.fromkeys((*prev.sources, *chunk.sources)))
        best_vector = max(
            (s for s in (prev.vector_score, chunk.vector_score) if s is not None),
            default=None,
        )
        best_rrf = max(
            (s for s in (prev.rrf_score, chunk.rrf_score) if s is not None),
            default=None,
        )
        best_rerank = max(
            (s for s in (prev.rerank_score, chunk.rerank_score) if s is not None),
            default=None,
        )
        updated[key] = replace(
            prev,
            score=max(prev.score, chunk.score),
            sources=merged_sources,
            vector_score=best_vector,
            vector_rank=_min_opt(prev.vector_rank, chunk.vector_rank),
            keyword_rank=_min_opt(prev.keyword_rank, chunk.keyword_rank),
            keyword_score=max(
                (s for s in (prev.keyword_score, chunk.keyword_score) if s is not None),
                default=None,
            ),
            rrf_score=best_rrf,
            rerank_score=best_rerank,
            graph_path=prev.graph_path or chunk.graph_path,
            graph_hops=prev.graph_hops or chunk.graph_hops,
            wiki_topic=prev.wiki_topic or chunk.wiki_topic,
            wiki_summary=prev.wiki_summary or chunk.wiki_summary,
        )
    return updated, added


def _min_opt(a: int | None, b: int | None) -> int | None:
    if a is None:
        return b
    if b is None:
        return a
    return min(a, b)


async def run_hybrid_search(
    query: str,
    permissions: list[str] | None,
    *,
    doc_filter: str | None = None,
    reason: str = "",
    top_k: int = 10,
) -> ToolExecutionResult:
    t0 = time.perf_counter()
    retriever = HybridRetriever()
    chunks = await retriever.search(
        query,
        recall_top_k=settings.retrieval_recall_top_k,
        final_top_k=max(top_k, 12),
        permission_tags=permissions,
    )
    if doc_filter and doc_filter.strip():
        needle = doc_filter.strip().casefold()
        matched = [c for c in chunks if needle in c.document_name.casefold()]
        others = [c for c in chunks if needle not in c.document_name.casefold()]
        chunks = (matched + others)[: max(top_k, 12)]
    else:
        chunks = chunks[: max(top_k, 12)]

    doc_names = list(dict.fromkeys(c.document_name for c in chunks[:5]))
    top_score = (
        round(chunks[0].vector_score, 4)
        if chunks and chunks[0].vector_score is not None
        else None
    )
    obs = (
        f"命中 {len(chunks)} 条片段，主要来源：{'、'.join(doc_names[:3])}"
        if doc_names
        else "未命中相关片段"
    )
    if doc_filter:
        obs = f"[过滤:{doc_filter}] " + obs
    return ToolExecutionResult(
        tool="hybrid_search",
        query=query,
        reason=reason or "混合检索相关制度与数据片段",
        chunks=chunks,
        observation=obs,
        duration_ms=int((time.perf_counter() - t0) * 1000),
        doc_filter=doc_filter,
        top_score=top_score,
    )


async def run_graph_traverse(
    entity: str,
    permissions: list[str] | None,
    *,
    reason: str = "",
    top_k: int = 8,
) -> ToolExecutionResult:
    t0 = time.perf_counter()
    try:
        async with AsyncSessionLocal() as session:
            chunks = await GraphRetriever(session).search(
                entity, top_k, permission_tags=permissions
            )
    except Exception:
        logger.exception("agent graph_traverse 异常: entity=%r", entity)
        chunks = []

    paths = list(dict.fromkeys(c.graph_path for c in chunks if c.graph_path))
    if paths:
        obs = f"遍历到 {len(paths)} 条图谱路径：{'；'.join(paths[:3])}"
    elif chunks:
        obs = f"命中 {len(chunks)} 条实体关联片段（来源：{chunks[0].document_name}）"
    else:
        obs = f"图谱中未找到实体「{entity}」的可见关系路径"

    note = f"[图谱路径/{entity}] " + "；".join(paths[:4]) if paths else None
    return ToolExecutionResult(
        tool="graph_traverse",
        query=entity,
        reason=reason or "遍历知识图谱查找实体关系与上下游依赖",
        chunks=chunks,
        observation=obs,
        note=note,
        duration_ms=int((time.perf_counter() - t0) * 1000),
        top_score=0.72 if paths else None,
    )


async def run_wiki_lookup(
    topic: str,
    permissions: list[str] | None,
    *,
    reason: str = "",
    top_k: int = 8,
) -> ToolExecutionResult:
    t0 = time.perf_counter()
    allow_pending = access.get() in ("owner", "manager") or bool(
        permissions and WILDCARD_PERMISSION_TAG in permissions
    )
    needle = topic.strip()
    chunks: list[RetrievedChunk] = []
    active_lines: list[str] = []
    pending_count = 0

    if needle:
        try:
            async with AsyncSessionLocal() as session:
                aliases = dict(
                    (
                        await session.execute(
                            select(Alias.alias, Alias.canonical).where(
                                Alias.library_id == base_id.get()
                            )
                        )
                    ).all()
                )
                candidates = {needle}
                low = needle.casefold()
                for alias, canonical in aliases.items():
                    if alias.casefold() in low or canonical.casefold() in low:
                        candidates.add(alias)
                        candidates.add(canonical)

                conds = []
                for term in candidates:
                    conds.append(Fact.subject.icontains(term, autoescape=True))
                    conds.append(Fact.target.icontains(term, autoescape=True))
                    conds.append(Fact.summary.icontains(term, autoescape=True))

                stmt = (
                    visible(permissions)
                    .where(or_(*conds))
                    .order_by(
                        (Fact.relation != "摘录").desc(),
                        func.length(Fact.subject),
                        Fact.created_at.desc(),
                    )
                    .limit(top_k * 2)
                )
                rows = (await session.execute(stmt)).all()
                # 审批提醒仅提供计数。工具笔记、反思和生成仅使用已发布的证据。
                if allow_pending:
                    pending_count = await session.scalar(
                        visible(permissions, reviewed_only=False)
                        .where(Fact.state == "pending", or_(*conds))
                        .with_only_columns(
                            func.count(Fact.id), maintain_column_froms=True
                        )
                    )
                seen_chunks: set[str] = set()
                for f, c, d in rows:
                    line = f"{fact_label(f)}（来源：{d.name}）"
                    if line not in active_lines:
                        active_lines.append(line)
                    cid = str(c.id)
                    if cid not in seen_chunks:
                        seen_chunks.add(cid)
                        chunks.append(
                            RetrievedChunk(
                                chunk_id=c.id,
                                document_id=d.id,
                                document_name=d.name,
                                content=c.content,
                                page_no=c.page_no,
                                section_path=c.section_path,
                                score=0.72,
                                sources=("wiki",)
                                if f.relation == "摘录"
                                else ("graph", "wiki"),
                                graph_path=fact_label(f)
                                if f.relation != "摘录"
                                else None,
                                graph_hops=1 if f.relation != "摘录" else None,
                                wiki_topic=f.subject,
                                wiki_summary=f.summary,
                            )
                        )
        except Exception:
            logger.exception("agent wiki_lookup 异常: topic=%r", topic)

    chunks = chunks[:top_k]
    parts: list[str] = []
    if active_lines:
        parts.append(f"生效 Wiki 事实 {len(active_lines)} 条")
    if pending_count:
        parts.append(
            f"⚠️ 检测到 {pending_count} 条待审批冲突提案（尚未发布，未入引用池）"
        )
    obs = "，".join(parts) if parts else f"未查到主题「{topic}」的 Wiki 词条"

    note_parts: list[str] = []
    if active_lines:
        note_parts.append("现行生效事实：" + "；".join(active_lines[:4]))
    note = f"[Wiki 词条/{topic}] " + " | ".join(note_parts) if note_parts else None

    return ToolExecutionResult(
        tool="wiki_lookup",
        query=topic,
        reason=reason or "查阅 Wiki 词条并检查是否存在未审批版本冲突",
        chunks=chunks,
        observation=obs,
        note=note,
        duration_ms=int((time.perf_counter() - t0) * 1000),
        top_score=0.78 if pending_count else (0.72 if active_lines else None),
    )


async def run_calculate(
    expression: str,
    *,
    reason: str = "",
) -> ToolExecutionResult:
    t0 = time.perf_counter()
    try:
        formatted, _ = safe_calculate(expression)
        obs = f"{expression} = {formatted}"
        note = f"[沙箱计算] {reason + '：' if reason else ''}{expression} = {formatted}"
    except Exception as exc:
        obs = f"计算表达式无效（{exc}）：{expression}"
        note = None
    return ToolExecutionResult(
        tool="calculate",
        query=expression,
        reason=reason or "执行精确数值计算",
        chunks=[],
        observation=obs,
        note=note,
        duration_ms=int((time.perf_counter() - t0) * 1000),
    )


async def run_global_summary(
    aspect: str,
    permissions: list[str] | None,
    *,
    reason: str = "",
    top_k: int = 10,
) -> ToolExecutionResult:
    """GraphRAG Global Search：跨全库知识社区与多文档聚合宏观摘要，专攻全库通盘总结类问题。"""
    t0 = time.perf_counter()
    from app.services.community import build_communities

    chunks: list[RetrievedChunk] = []
    comm_lines: list[str] = []
    try:
        # 1. 拉取当前权限可见的 Top 知识社区结构
        async with AsyncSessionLocal() as session:
            communities = await build_communities(
                session, permissions, max_communities=8
            )
        for comm in communities[:6]:
            comm_lines.append(
                f"{comm['title']}（{comm['node_count']} 实体，文档：{'/'.join(comm['documents'][:2])}）："
                + "；".join(comm["sample_edges"][:2])
            )

        # 2. 按主题做宽召回，并按文档去重（每篇文档最多取 1~2 条），确保覆盖尽量多的制度/章节
        retriever = HybridRetriever()
        raw_hits = await retriever.search(
            aspect,
            recall_top_k=max(30, settings.retrieval_recall_top_k),
            final_top_k=30,
            permission_tags=permissions,
        )
        per_doc: dict[str, int] = {}
        for h in raw_hits:
            dkey = str(h.document_id)
            if per_doc.get(dkey, 0) >= 2:
                continue
            per_doc[dkey] = per_doc.get(dkey, 0) + 1
            chunks.append(h)
            if len(chunks) >= top_k:
                break
    except Exception:
        logger.exception("agent global_summary 异常: aspect=%r", aspect)

    doc_names = list(dict.fromkeys(c.document_name for c in chunks))
    obs = (
        f"扫描 {len(comm_lines)} 个知识社区，跨 {len(doc_names)} 份文档汇总 {len(chunks)} 条代表证据："
        + "、".join(doc_names[:4])
        if doc_names
        else f"已扫描 {len(comm_lines)} 个知识社区，未命中匹配文档"
    )
    note = (
        f"[全局社区摘要/{aspect}] " + " | ".join(comm_lines[:4])
        if comm_lines
        else None
    )
    return ToolExecutionResult(
        tool="global_summary",
        query=aspect,
        reason=reason or "跨全库知识社区与多文档执行宏观总结（Global Search）",
        chunks=chunks,
        observation=obs,
        note=note,
        duration_ms=int((time.perf_counter() - t0) * 1000),
        top_score=round(chunks[0].vector_score, 4)
        if chunks and chunks[0].vector_score is not None
        else None,
    )

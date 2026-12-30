"""document_chunks 表访问层。"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.scope import base_id, evaluation_docs, search_docs
from app.core.config import settings
from app.db.models import Document, DocumentChunk, KnowledgeFact

# 通配权限标签：admin 角色持有，含义"无视权限过滤"
WILDCARD_PERMISSION_TAG = "*"


def _permission_where(permission_tags: list[str] | None) -> ColumnElement[bool] | None:
    """构造文档可见性 WHERE 条件。

    - None：调用方（评测 / 启动期种子）显式不限制
    - 含 "*"：admin 通配，不加条件
    - 其他：'空权限标签视为公开' OR '数组重叠'

    返回 None 表示不附加任何额外 WHERE；非 None 时由调用方 .where() 拼上。
    """
    scope = Document.library_id == base_id.get()
    if evaluation_docs.get() is not None:
        scope = scope & Document.id.in_(evaluation_docs.get())
    if search_docs.get() is not None:
        scope = scope & Document.id.in_(search_docs.get())
    if permission_tags is None or WILDCARD_PERMISSION_TAG in permission_tags:
        return scope
    return scope & or_(
        func.cardinality(Document.permission_tags) == 0,
        Document.permission_tags.op("&&")(permission_tags),
    )


@dataclass(frozen=True)
class ChunkStats:
    """单个文档下的 chunk 长度统计。

    全部 None 表示该文档当前没有任何 chunk（未入库 / 入库失败）。
    """

    total: int
    avg_length: int
    min_length: int
    max_length: int


# 审核后拆出的失效说法与原切片序号相同，排在它后面。加上 id，翻页时才不会重复或遗漏
_IN_ORDER = (
    DocumentChunk.chunk_index,
    DocumentChunk.created_at,
    DocumentChunk.id,
)


def _published():
    """保守隔离整个混合切片，禁止未发布的原文通过其他有效关系进入生成上下文。"""
    facts = (
        select(KnowledgeFact.id)
        .correlate(DocumentChunk)
        .where(KnowledgeFact.chunk_id == DocumentChunk.id)
    )
    return ~facts.where(KnowledgeFact.state != "active").exists()


class DocumentChunkRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def bulk_add(self, chunks: Sequence[DocumentChunk]) -> None:
        if not chunks:
            return
        self.session.add_all(chunks)
        await self.session.flush()

    async def delete_by_document(self, document_id: UUID) -> None:
        stmt = delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        await self.session.execute(stmt)

    async def delete_by_ids(self, chunk_ids: Sequence[UUID]) -> None:
        """按 id 批量删除：增量索引"删除失效 chunks"用。"""
        if not chunk_ids:
            return
        stmt = delete(DocumentChunk).where(DocumentChunk.id.in_(list(chunk_ids)))
        await self.session.execute(stmt)

    async def list_all_by_document(self, document_id: UUID) -> list[DocumentChunk]:
        """拉取一篇文档的全部 chunks。

        增量索引比对旧 chunk_hash 用；文档 chunks 数量上限受 splitter 控制
        （单文档 50MB → 数百条 chunk 量级），一次性加载内存可承受。
        """
        stmt = (
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(*_IN_ORDER)
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def list_paginated_by_document(
        self,
        document_id: UUID,
        page: int,
        page_size: int,
    ) -> tuple[list[DocumentChunk], int]:
        offset = (page - 1) * page_size
        items_stmt = (
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(*_IN_ORDER)
            .offset(offset)
            .limit(page_size)
        )
        count_stmt = (
            select(func.count())
            .select_from(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
        )
        items = (await self.session.execute(items_stmt)).scalars().all()
        total = (await self.session.execute(count_stmt)).scalar_one()
        return list(items), int(total)

    async def get_for_document(
        self, document_id: UUID, chunk_id: UUID
    ) -> DocumentChunk | None:
        """按 document_id + chunk_id 双条件查询。

        强校验归属，避免拿 A 文档的 id 越权读 B 文档的 chunk。
        """
        stmt = select(DocumentChunk).where(
            DocumentChunk.id == chunk_id,
            DocumentChunk.document_id == document_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def keyword_search(
        self,
        query: str,
        top_k: int,
        *,
        permission_tags: list[str] | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """中文全文检索 Top-K：zhparser 去停用词 OR 检索 + ts_rank_cd 词距覆盖打分。

        旧版 `plainto_tsquery` 会把整句问句（含「多少/分别/是/以及」等虚词）全部用 AND 拼接，
        导致自然语言长问句在线上频繁返回 0 条。新版先经同一套 chinese_zh 分词器提取有效词元、
        过滤常见虚词，再构造 OR tsquery 并用 ts_rank_cd(..., 32) 让命中词越多且距离越近的切片排最前。
        """
        import re
        from sqlalchemy import text

        _ZH_STOP = {
            "的", "了", "是", "在", "有", "和", "与", "及", "或", "为", "对", "按", "被", "把",
            "从", "到", "将", "给", "由", "中", "上", "下", "里", "等", "之", "于", "而", "且",
            "多少", "什么", "怎么", "如何", "哪些", "哪个", "哪一", "是否", "能否", "可以",
            "需要", "应该", "分别", "以及", "同时", "并且", "如果", "假如", "请问", "帮我",
            "一下", "一个", "这个", "那个", "这些", "那些", "目前", "现在", "具体", "相关",
            "根据", "结合", "综合", "对比", "比较", "分析", "计算", "说明", "介绍", "查询",
            "属于", "归属", "涉及", "针对", "关于", "对于", "按照", "依据", "通过", "进行",
            "规定", "要求", "标准", "情况", "方面", "问题", "内容", "信息", "数据", "资料",
        }
        if settings.local_mode:
            from app.ingestion.local import terms

            raw_words = sorted(terms(query))[:128]
        else:
            lex_rows = (
                await self.session.execute(
                    text(
                        "SELECT unnest(tsvector_to_array(to_tsvector('chinese_zh', :q)))"
                    ),
                    {"q": query},
                )
            ).scalars().all()
            raw_words = [str(w) for w in lex_rows]
            # 补充英文/数字/产品代号（如 P8 / GPU / QPS / 2025 / 600）防止中文分词遗漏
            for tok in re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{1,20}|\d+(?:\.\d+)?", query):
                raw_words.append(tok.lower())

        clean_words: list[str] = []
        seen: set[str] = set()
        for w in raw_words:
            tok = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff_]+", "", w).strip().lower()
            if not tok or tok in seen or tok in _ZH_STOP:
                continue
            if len(tok) == 1 and not tok.isdigit():
                continue
            seen.add(tok)
            clean_words.append(tok)
            if len(clean_words) >= 24:
                break

        if not clean_words:
            return []

        from sqlalchemy import case

        tsquery = func.to_tsquery("chinese_zh", " | ".join(clean_words))
        # 结合「去重命中词数」与 ts_rank_cd：防止单个高频词（如公司法里反复出现的「股东」）压过同时命中 6~7 个查询词的正文
        distinct_hits = sum(
            case(
                (
                    DocumentChunk.content_tsv.op("@@")(
                        func.to_tsquery("chinese_zh", w)
                    ),
                    1.0,
                ),
                else_=0.0,
            )
            for w in clean_words
        )
        rank_expr = distinct_hits * 0.35 + func.ts_rank_cd(
            DocumentChunk.content_tsv, tsquery, 32
        )
        conditions: list[ColumnElement[bool]] = [
            Document.status == "ready",
            _published(),
            DocumentChunk.content_tsv.op("@@")(tsquery),
        ]
        perm_where = _permission_where(permission_tags)
        if perm_where is not None:
            conditions.append(perm_where)

        stmt = (
            select(DocumentChunk, rank_expr.label("rank"))
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(and_(*conditions))
            .order_by(rank_expr.desc())
            .limit(top_k)
            .options(selectinload(DocumentChunk.document))
        )
        rows = (await self.session.execute(stmt)).all()
        return [(chunk, float(rank)) for chunk, rank in rows]

    async def vector_search(
        self,
        query_embedding: list[float],
        top_k: int,
        *,
        permission_tags: list[str] | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """按 cosine 距离做 Top-K 向量检索。

        - 仅检索状态为 ready 的文档（避免拿到尚未完成入库的脏 chunk）
        - permission_tags：用户有效权限标签；None / 含 "*" 不限；其他按数组重叠 + 空标签公开
        - 返回 (chunk, distance) 列表，distance 越小越相似（pgvector cosine_distance）
        - 用 selectinload 把所属 Document 一并加载，方便上层直接读 document.name
          而不会再发 N 次 lazy load 查询
        """
        from sqlalchemy import text

        if permission_tags is not None or search_docs.get() is not None:
            await self.session.execute(
                text("SET LOCAL hnsw.iterative_scan = strict_order")
            )
        distance = DocumentChunk.embedding.cosine_distance(query_embedding)
        conditions: list[ColumnElement[bool]] = [
            Document.status == "ready",
            _published(),
        ]
        perm_where = _permission_where(permission_tags)
        if perm_where is not None:
            conditions.append(perm_where)

        stmt = (
            select(DocumentChunk, distance.label("distance"))
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(and_(*conditions))
            .order_by(distance.asc())
            .limit(top_k)
            .options(selectinload(DocumentChunk.document))
        )
        rows = (await self.session.execute(stmt)).all()
        return [(chunk, float(dist)) for chunk, dist in rows]

    async def all_visible(
        self, ids: set[UUID] | dict[UUID, str], permissions: list[str]
    ) -> bool:
        if isinstance(ids, dict):
            return await self.quotes_current(ids, permissions, allow_projections=True)
        stmt = (
            select(func.count(DocumentChunk.id))
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_(ids), Document.status == "ready", _published())
        )
        condition = _permission_where(permissions)
        if condition is not None:
            stmt = stmt.where(condition)
        return await self.session.scalar(stmt) == len(ids)

    async def published_sources(
        self, ids: set[UUID], permissions: list[str]
    ) -> dict[UUID, tuple[str, int | None, str]]:
        """按当前库和权限一次读取已发布切片的正文、页码和文档名。"""
        if not ids:
            return {}
        stmt = (
            select(
                DocumentChunk.id,
                DocumentChunk.content,
                DocumentChunk.page_no,
                Document.name,
            )
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(DocumentChunk.id.in_(ids), Document.status == "ready", _published())
        )
        condition = _permission_where(permissions)
        if condition is not None:
            stmt = stmt.where(condition)
        return {
            cid: (content, page, name)
            for cid, content, page, name in await self.session.execute(stmt)
        }

    async def quotes_current(
        self,
        quotes: dict[UUID, str],
        permissions: list[str],
        *,
        allow_projections: bool = False,
    ) -> bool:
        """普通引用必须逐字匹配，流式复核还允许隔离表中已审核的行。"""
        if any(not quote for quote in quotes.values()):
            return False
        current = await self.published_sources(set(quotes), permissions)
        if any(content != quotes[cid] for cid, (content, _, _) in current.items()):
            return False
        missing = {cid: quote for cid, quote in quotes.items() if cid not in current}
        if not missing:
            return True
        if not allow_projections:
            return False

        from app.retrieval.evidence import valid_projections

        projected = await valid_projections(self.session, permissions, missing)
        return projected.keys() == missing.keys()

    async def count_visible(
        self,
        *,
        permission_tags: list[str] | None = None,
    ) -> int:
        """统计可见 chunks 总数。仅命中 status='ready' 文档，与检索口径一致。

        MCP get_knowledge_base_stats 用：让外部 Agent 看到的"知识库规模"
        与实际可被检索到的 chunk 数量对齐。
        """
        stmt = (
            select(func.count())
            .select_from(DocumentChunk)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(Document.status == "ready")
        )
        perm_where = _permission_where(permission_tags)
        if perm_where is not None:
            stmt = stmt.where(perm_where)
        return int((await self.session.execute(stmt)).scalar_one())

    async def get_stats(self, document_id: UUID) -> ChunkStats | None:
        """一条聚合 SQL 拿到 count/avg/min/max，避免在 Python 侧再扫一遍 chunks。"""
        length = func.char_length(DocumentChunk.content)
        stmt = select(
            func.count().label("total"),
            func.avg(length).label("avg_len"),
            func.min(length).label("min_len"),
            func.max(length).label("max_len"),
        ).where(DocumentChunk.document_id == document_id)
        row = (await self.session.execute(stmt)).one()
        if not row.total:
            return None
        return ChunkStats(
            total=int(row.total),
            avg_length=int(row.avg_len or 0),
            min_length=int(row.min_len or 0),
            max_length=int(row.max_len or 0),
        )

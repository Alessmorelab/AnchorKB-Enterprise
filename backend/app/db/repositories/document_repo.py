"""documents 表访问层。

约定：repository 不负责 commit，事务边界由 service 层控制。
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.scope import base_id
from app.db.models import Document, DocumentStatus
from app.db.repositories.chunk_repo import _permission_where
from app.ingestion.filetype import MIME_BY_SUFFIX

_FORMAT_MIME_TYPES: dict[str, tuple[str, ...]] = {
    "pdf": ("application/pdf",),
    "docx": (MIME_BY_SUFFIX[".docx"],),
    "xlsx": (MIME_BY_SUFFIX[".xlsx"], MIME_BY_SUFFIX[".csv"]),
    "pptx": (MIME_BY_SUFFIX[".pptx"],),
    "txt": (MIME_BY_SUFFIX[".txt"],),
    "md": ("text/markdown", "text/x-markdown"),
    "html": ("text/html", "application/xhtml+xml"),
}


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(
        self,
        document_id: UUID,
        *,
        permission_tags: list[str] | None = None,
    ) -> Document | None:
        """按 id 查文档；非 None permission_tags 时叠加可见性过滤。"""
        perm_where = _permission_where(permission_tags)
        stmt = select(Document).where(Document.id == document_id)
        if perm_where is not None:
            stmt = stmt.where(perm_where)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_hash(self, file_hash: str) -> Document | None:
        stmt = select(Document).where(
            Document.library_id == base_id.get(), Document.file_hash == file_hash
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def add(self, document: Document) -> Document:
        self.session.add(document)
        await self.session.flush()
        return document

    async def update_status(
        self,
        document_id: UUID,
        status: DocumentStatus,
        *,
        error_message: str | None = None,
    ) -> None:
        doc = await self.session.get(Document, document_id)
        if doc is None:
            return
        doc.status = status
        # 仅在显式传入时覆盖；保留 None 语义供成功状态清空之前的错误信息
        if error_message is not None or status != DocumentStatus.FAILED:
            doc.error_message = error_message

    async def list_paginated(
        self,
        page: int,
        page_size: int,
        *,
        status: DocumentStatus | None = None,
        name_query: str | None = None,
        file_format: str | None = None,
        permission_tags: list[str] | None = None,
    ) -> tuple[list[Document], int]:
        """文档列表分页。搜索与筛选都在分页前完成，total 为筛选后的总数。

        permission_tags：None / 含 "*" 不限；其他按 documents.permission_tags 可见性过滤。
        """
        conditions: list[ColumnElement[bool]] = []
        if status is not None:
            conditions.append(Document.status == status)
        if name_query and name_query.strip():
            conditions.append(
                Document.name.icontains(name_query.strip(), autoescape=True)
            )
        if file_format is not None:
            conditions.append(Document.mime_type.in_(_FORMAT_MIME_TYPES[file_format]))
        perm_where: ColumnElement[bool] | None = _permission_where(permission_tags)
        if perm_where is not None:
            conditions.append(perm_where)
        # 批量导入时 created_at 可能相同，补 id 保证翻页不重不漏
        items_stmt = (
            select(Document)
            .where(*conditions)
            .order_by(Document.created_at.desc(), Document.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        count_stmt = select(func.count()).select_from(Document).where(*conditions)
        items = (await self.session.execute(items_stmt)).scalars().all()
        total = (await self.session.execute(count_stmt)).scalar_one()
        return list(items), int(total)

    async def count_by_status(
        self, *, permission_tags: list[str] | None = None
    ) -> dict[str, int]:
        stmt = select(Document.status, func.count()).group_by(Document.status)
        perm_where = _permission_where(permission_tags)
        if perm_where is not None:
            stmt = stmt.where(perm_where)
        return {
            status: int(n) for status, n in (await self.session.execute(stmt)).all()
        }

    async def delete(self, document: Document) -> None:
        """删除文档。chunks 走 ORM 级联删除（Document.chunks 配了 delete-orphan）。"""
        await self.session.delete(document)

    async def count(
        self,
        *,
        permission_tags: list[str] | None = None,
    ) -> int:
        """统计可见文档总数。MCP get_knowledge_base_stats 用。"""
        stmt = select(func.count()).select_from(Document)
        perm_where = _permission_where(permission_tags)
        if perm_where is not None:
            stmt = stmt.where(perm_where)
        return int((await self.session.execute(stmt)).scalar_one())

    async def get_last_indexed_at(
        self,
        *,
        permission_tags: list[str] | None = None,
    ) -> datetime | None:
        """最近一次进入 ready 状态的文档时间。

        用 updated_at 而非 created_at：reindex 成功后 updated_at 会刷新，
        外部 Agent 看到的"最近一次入库"含义里包含增量重建。
        """
        stmt = select(func.max(Document.updated_at)).where(
            Document.status == DocumentStatus.READY
        )
        perm_where = _permission_where(permission_tags)
        if perm_where is not None:
            stmt = stmt.where(perm_where)
        return (await self.session.execute(stmt)).scalar_one_or_none()

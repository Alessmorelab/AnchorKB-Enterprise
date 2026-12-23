"""文档管理业务动作：上传、查询、列表、改权限标签、重新索引。

第 11 章：所有读接口透传 permission_tags 做可见性过滤；上传 / 删除 / 重试 / 改标签由
路由层用 CurrentAdmin 强约束（admin 视角调用 service 时传 permission_tags=None）。

第 12 章：解析 / embedding / 入库任务移交 Celery；service 落库 ingestion_tasks
后只负责调 `.delay`，由 worker 真正执行 pipeline。
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import UploadFile
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.models import (
    Document,
    DocumentChunk,
    DocumentStatus,
    IngestionTask,
    IngestionTaskType,
    KnowledgeFact,
)
from app.db.repositories.chunk_repo import (
    ChunkStats,
    DocumentChunkRepository,
)
from app.db.repositories.document_repo import DocumentRepository
from app.db.repositories.ingestion_task_repo import IngestionTaskRepository
from app.ingestion import embedder, filetype
from app.ingestion.splitter import content_hash
from app.ingestion.tasks import ingest_document_task, reindex_document_task
from app.services import audit
from app.services.semantic_cache_service import invalidate_semantic_cache
from app.storage.file_service import FileService, get_file_service

logger = get_logger(__name__)

# 删除允许的状态：终态 + uploading（uploading 时后台任务还没真正写 chunks）
_DELETABLE_STATUSES = frozenset(
    {DocumentStatus.READY, DocumentStatus.FAILED, DocumentStatus.UPLOADING}
)


@dataclass(frozen=True)
class KnowledgeBaseStats:
    """知识库整体规模快照，按调用者权限范围统计。

    chunk_count 仅计入 status='ready' 的文档，与检索可见性一致；
    last_indexed_at 取最近一次 ready 文档的 updated_at（含 reindex 后的刷新）。
    """

    document_count: int
    chunk_count: int
    last_indexed_at: datetime | None


def _normalize_tags(tags: Sequence[str] | None) -> list[str]:
    """去空白、去空串、去重；None 视为空数组。"""
    if not tags:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for tag in tags:
        t = tag.strip()
        if not t or t in seen:
            continue
        seen.add(t)
        result.append(t)
    return result


class DocumentService:
    def __init__(
        self, session: AsyncSession, file_service: FileService | None = None
    ) -> None:
        self.session = session
        self.repo = DocumentRepository(session)
        self.chunk_repo = DocumentChunkRepository(session)
        self.task_repo = IngestionTaskRepository(session)
        self.file_service = file_service or get_file_service()

    def _log(self, action: str, doc: Document, **detail) -> None:
        audit.record(
            self.session, action, target_id=doc.id, target_name=doc.name, **detail
        )

    async def upload(
        self,
        file: UploadFile,
        *,
        created_by: UUID | None = None,
        permission_tags: Sequence[str] | None = None,
        viewer_tags: list[str] | None = None,
    ) -> Document:
        """viewer_tags 为上传者的有效标签，None 表示不限。"""
        mime_type, suffix = filetype.resolve(file.filename, file.content_type)

        content = await file.read()
        max_bytes = settings.upload_max_size_mb * 1024 * 1024
        if len(content) == 0:
            raise ValidationError("上传文件为空")
        if len(content) > max_bytes:
            raise ValidationError(f"文件超过 {settings.upload_max_size_mb} MB 上限")
        filetype.inspect(suffix, content)

        file_hash = hashlib.sha256(content).hexdigest()

        existing = await self.repo.get_by_hash(file_hash)
        if existing is not None:
            # 内容相同则复用现有记录。上传者看不到它时不能返回其名称和标签
            visible = await self.repo.get_by_id(
                existing.id, permission_tags=viewer_tags
            )
            if visible is None:
                raise ConflictError(
                    "内容相同的文件已经存在，但你没有查看权限，请联系管理员"
                )
            logger.info("file_hash hit, reuse document: %s", existing.id)
            return existing

        object_key = await self.file_service.upload(
            content=content,
            file_hash=file_hash,
            suffix=suffix,
            mime_type=mime_type,
        )

        document = Document(
            name=file.filename or f"{file_hash}{suffix}",
            file_hash=file_hash,
            mime_type=mime_type,
            size=len(content),
            storage_provider="local" if settings.disk_storage else "cos",
            cos_bucket=self.file_service.bucket,
            cos_object_key=object_key,
            cos_region=self.file_service.region,
            status=DocumentStatus.UPLOADING,
            permission_tags=_normalize_tags(permission_tags),
            created_by=created_by,
        )
        await self.repo.add(document)
        task = await self.task_repo.create(document.id, IngestionTaskType.INGEST)
        self._log("document.upload", document, size=document.size)
        await self.session.commit()
        await self.session.refresh(document)

        # commit 之后 Celery worker 用独立 session 才能查到刚落库的 document / task
        await self._enqueue_ingest(document, task)
        return document

    async def _enqueue_ingest(self, doc: Document, task: IngestionTask) -> None:
        """投递失败时立即转为失败状态，用户可直接重试，不必等待超时回收。"""
        try:
            ingest_document_task.delay(str(doc.id), str(task.id))
        except Exception as exc:
            logger.exception("ingest enqueue failed: document_id=%s", doc.id)
            doc.status = DocumentStatus.FAILED
            doc.error_message = "任务排队失败，请重试"
            await self.task_repo.mark_failed(task.id, "排队失败")
            await self.session.commit()
            raise ValidationError("任务排队失败，请稍后在文档列表中重试") from exc

    async def get(
        self,
        document_id: UUID,
        *,
        permission_tags: list[str] | None = None,
    ) -> Document:
        doc = await self.repo.get_by_id(document_id, permission_tags=permission_tags)
        if doc is None:
            raise NotFoundError("文档不存在")
        return doc

    async def list_documents(
        self,
        page: int,
        page_size: int,
        *,
        status: DocumentStatus | None = None,
        name_query: str | None = None,
        file_format: str | None = None,
        permission_tags: list[str] | None = None,
    ) -> tuple[list[Document], int]:
        return await self.repo.list_paginated(
            page,
            page_size,
            status=status,
            name_query=name_query,
            file_format=file_format,
            permission_tags=permission_tags,
        )

    async def count_by_status(
        self, *, permission_tags: list[str] | None = None
    ) -> dict[str, int]:
        return await self.repo.count_by_status(permission_tags=permission_tags)

    async def delete(self, document_id: UUID) -> None:
        """删除文档。

        DB 是真相之源：先删 DB 行再删 COS object，COS 删除失败仅打 warning，
        避免出现"DB 还在 / 用户以为删了"的更糟状态。
        """
        doc = await self.repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("文档不存在")

        if doc.pending or doc.status not in _DELETABLE_STATUSES:
            raise ValidationError("文档处理中，请等待完成或失败后再删除")

        object_key = doc.cos_object_key
        self._log("document.delete", doc, version=doc.version)
        await self.repo.delete(doc)
        await self.session.commit()

        for key in {object_key, *(v["cos_object_key"] for v in doc.versions)}:
            await self.file_service.delete(key)
        logger.info("document deleted: id=%s", document_id)

    async def retry(self, document_id: UUID) -> Document:
        """从 failed 重新触发 ingest。"""
        doc = await self.repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("文档不存在")
        if doc.status != DocumentStatus.FAILED:
            raise ValidationError("仅失败状态的文档支持重试")

        # 防御性清场：理论上 failed 文档不会有 chunks，但写 chunks 阶段失败时可能残留
        await self.chunk_repo.delete_by_document(document_id)
        doc.status = DocumentStatus.UPLOADING
        doc.error_message = None
        task = await self.task_repo.create(doc.id, IngestionTaskType.INGEST)
        self._log("document.retry", doc)
        await self.session.commit()
        await self.session.refresh(doc)

        await self._enqueue_ingest(doc, task)
        logger.info("document retry scheduled: id=%s", document_id)
        return doc

    async def reindex(
        self,
        document_id: UUID,
        file: UploadFile,
    ) -> Document:
        """用新文件替换原文档并触发增量重建。

        - 只允许 READY / FAILED 状态触发，避免与正在进行的 ingest 抢资源
        - 文件 MIME 必须与原文档一致：避免「PDF 文档被 Markdown 覆盖」造成的
          预览 / 下载链路状态混乱
        - 新文件覆盖到 COS 的同一个 object_key，version+1 由 worker 在 reindex
          成功后才提交，避免失败的话用户列表里看到版本号但内容没变
        """
        doc = await self.repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("文档不存在")
        if doc.status not in {DocumentStatus.READY, DocumentStatus.FAILED}:
            raise ValidationError("文档处理中，请等待完成或失败后再重新索引")

        mime_type, suffix = filetype.resolve(file.filename, file.content_type)
        if mime_type != doc.mime_type:
            raise ValidationError("新版本的文件类型必须与原文档一致")

        content = await file.read()
        max_bytes = settings.upload_max_size_mb * 1024 * 1024
        if len(content) == 0:
            raise ValidationError("上传文件为空")
        if len(content) > max_bytes:
            raise ValidationError(f"文件超过 {settings.upload_max_size_mb} MB 上限")
        filetype.inspect(suffix, content)

        new_hash = hashlib.sha256(content).hexdigest()
        if new_hash == doc.file_hash:
            # 内容完全一致没有重建必要，避免重复上传相同内容浪费 embedding 配额
            raise ValidationError("文件内容与现有版本一致，无需重新索引")

        if await self.repo.get_by_hash(new_hash):
            raise ValidationError("已存在内容相同的其他文档")
        if doc.pending:
            raise ValidationError("已有待发布版本")
        key = await self.file_service.upload(
            content=content, file_hash=new_hash, suffix=suffix, mime_type=mime_type
        )
        return await self.stage(
            doc,
            dict(
                name=file.filename or doc.name,
                file_hash=new_hash,
                size=len(content),
                cos_object_key=key,
            ),
        )

    async def stage(self, doc, payload):
        version = doc.version
        await self.session.refresh(doc, with_for_update=True)
        if (
            doc.pending
            or doc.version != version
            or doc.status not in ("ready", "failed")
        ):
            raise ValidationError("文档已变化，请刷新")
        task = await self.task_repo.create(doc.id, IngestionTaskType.REINDEX)
        doc.pending = {**payload, "task": str(task.id)}
        restored = payload.get("version")
        if restored:
            self._log("document.restore", doc, version=restored)
        else:
            self._log("document.reindex", doc, file=payload["name"])
        await self.session.commit()
        await self.session.refresh(doc)
        try:
            reindex_document_task.delay(str(doc.id), str(task.id))
        except Exception as exc:
            doc.pending = None
            await self.task_repo.mark_failed(task.id, "排队失败")
            await self.session.commit()
            raise ValidationError("排队失败，原版本仍可用") from exc
        return doc

    async def get_latest_task(self, document_id: UUID) -> IngestionTask | None:
        return await self.task_repo.get_latest_by_document(document_id)

    async def get_latest_tasks(
        self, document_ids: list[UUID]
    ) -> dict[UUID, IngestionTask]:
        return await self.task_repo.latest_by_documents(document_ids)

    async def update_permission_tags(
        self, document_id: UUID, tags: Sequence[str]
    ) -> Document:
        """admin 修改文档可见性标签。"""
        doc = await self.repo.get_by_id(document_id)
        if doc is None:
            raise NotFoundError("文档不存在")
        from app.services.knowledge import retag

        before = list(doc.permission_tags)
        await retag(self.session, doc, _normalize_tags(tags))
        self._log(
            "document.tags",
            doc,
            before="、".join(before) or "全员",
            after="、".join(doc.permission_tags) or "全员",
        )
        await self.session.commit()
        await self.session.refresh(doc)
        return doc

    async def list_chunks(
        self,
        document_id: UUID,
        page: int,
        page_size: int,
        *,
        permission_tags: list[str] | None = None,
    ) -> tuple[list[DocumentChunk], int, ChunkStats | None]:
        # 先确保 document 存在 + 当前用户可见
        await self.get(document_id, permission_tags=permission_tags)
        items, total = await self.chunk_repo.list_paginated_by_document(
            document_id, page, page_size
        )
        stats = await self.chunk_repo.get_stats(document_id)
        return items, total, stats

    async def get_stats(
        self,
        *,
        permission_tags: list[str] | None = None,
    ) -> KnowledgeBaseStats:
        """聚合 documents / chunks 总数与最新入库时间。

        permission_tags：admin 视角传 None 不限；普通用户传合并后的有效标签，
        三处统计 SQL 共用 `_permission_where` 保证可见性一致。
        """
        document_count = await self.repo.count(permission_tags=permission_tags)
        chunk_count = await self.chunk_repo.count_visible(
            permission_tags=permission_tags
        )
        last_indexed_at = await self.repo.get_last_indexed_at(
            permission_tags=permission_tags
        )
        return KnowledgeBaseStats(
            document_count=document_count,
            chunk_count=chunk_count,
            last_indexed_at=last_indexed_at,
        )

    async def get_chunk(
        self,
        document_id: UUID,
        chunk_id: UUID,
        *,
        permission_tags: list[str] | None = None,
    ) -> DocumentChunk:
        # 双重校验：先确保用户能看到 document，再校验 chunk 归属
        await self.get(document_id, permission_tags=permission_tags)
        chunk = await self.chunk_repo.get_for_document(document_id, chunk_id)
        if chunk is None:
            raise NotFoundError("Chunk 不存在")
        return chunk

    async def _lock_chunk(
        self, doc: Document, chunk: DocumentChunk, *, version: int, chunk_hash: str
    ) -> None:
        """锁定文档后复核。重建或他人编辑已改动切片时拒绝覆盖。"""
        from app.services.knowledge import lock

        await lock(self.session)
        await self.session.refresh(doc, with_for_update=True)
        current = await self.chunk_repo.get_for_document(doc.id, chunk.id)
        if current is not None:
            await self.session.refresh(current)
        if (
            current is None
            or doc.status != DocumentStatus.READY
            or doc.pending
            or doc.version != version
            or current.chunk_hash != chunk_hash
        ):
            raise ConflictError("文档或切片已变化，请刷新后重试")

    async def update_chunk(
        self,
        document_id: UUID,
        chunk_id: UUID,
        *,
        content: str,
        section_path: str | None = None,
        permission_tags: list[str] | None = None,
    ) -> DocumentChunk:
        """编辑切片：正文、向量、指纹与图谱事实在同一事务内切换。

        section_path 为 None 表示不修改，空串表示清空。
        """
        from app.services.knowledge import prepare_facts, save_facts

        content = content.strip()
        if not content:
            raise ValidationError("切片内容不能为空")
        doc = await self.get(document_id, permission_tags=permission_tags)
        chunk = await self.get_chunk(
            document_id, chunk_id, permission_tags=permission_tags
        )
        if doc.status != DocumentStatus.READY or doc.pending:
            raise ConflictError("文档处理中，请等待完成后再编辑切片")
        version, old_hash, name = doc.version, chunk.chunk_hash, doc.name
        changed = content != chunk.content
        # 模型调用较慢，先释放数据库连接，在锁外完成
        await self.session.commit()
        if changed:
            [vector] = await embedder.get_embeddings().aembed_documents([content])
            facts = await prepare_facts([(chunk_id, content)], name)

        await self._lock_chunk(doc, chunk, version=version, chunk_hash=old_hash)
        if section_path is not None:
            chunk.section_path = section_path.strip() or None
        if changed:
            chunk.content = content
            chunk.embedding = vector
            chunk.chunk_hash = content_hash(content)
            chunk.extra_metadata = {
                **chunk.extra_metadata,
                "chunk_hash": chunk.chunk_hash,
            }
            # 旧事实的依据已不存在，与新正文的事实一起替换，冲突照常进入审批
            await self.session.execute(
                delete(KnowledgeFact).where(KnowledgeFact.chunk_id == chunk_id)
            )
            await save_facts(self.session, doc, facts, {chunk_id})
        self._log("chunk.update", doc, chunk=chunk.chunk_index + 1)
        await self.session.commit()
        await self.session.refresh(chunk)
        await invalidate_semantic_cache()
        return chunk

    async def delete_chunk(
        self,
        document_id: UUID,
        chunk_id: UUID,
        *,
        permission_tags: list[str] | None = None,
    ) -> None:
        doc = await self.get(document_id, permission_tags=permission_tags)
        chunk = await self.get_chunk(
            document_id, chunk_id, permission_tags=permission_tags
        )
        await self._lock_chunk(
            doc, chunk, version=doc.version, chunk_hash=chunk.chunk_hash
        )
        self._log("chunk.delete", doc, chunk=chunk.chunk_index + 1)
        await self.chunk_repo.delete_by_ids([chunk_id])
        await self.session.commit()
        await invalidate_semantic_cache()

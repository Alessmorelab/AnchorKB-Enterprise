"""文档入库 / 增量索引流水线。

第 12 章重构：
- 由 Celery worker 调度（`app/ingestion/tasks.py`）
- 每次任务全程驱动一条 `ingestion_tasks` 记录的生命周期：pending → running → success/failed
- 增量索引按 `chunk_hash` 对齐：删除失效、保留命中、对新增项重新 embedding
"""

import asyncio
from uuid import UUID, uuid4
from app.core.scope import base_id
from app.services.knowledge import lock, prepare_facts, save_facts

from langchain_core.documents import Document as LangChainDocument

from app.core.logging import get_logger
from app.db.models import Document, DocumentChunk, DocumentStatus
from app.db.repositories.chunk_repo import DocumentChunkRepository
from app.db.repositories.document_repo import DocumentRepository
from app.db.repositories.ingestion_task_repo import IngestionTaskRepository
from app.db.session import AsyncSessionLocal
from app.ingestion import embedder, parser, splitter
from app.services.knowledge import compile_document
from app.storage.file_service import get_file_service

logger = get_logger(__name__)


async def _set_status(
    document_id: UUID,
    status: DocumentStatus,
    *,
    error_message: str | None = None,
) -> None:
    """状态变更独立事务：避免长事务、保证前端轮询能立即看到中间态。"""
    async with AsyncSessionLocal() as session:
        repo = DocumentRepository(session)
        await repo.update_status(document_id, status, error_message=error_message)
        await session.commit()


async def _mark_task(task_id: UUID, *, running: bool = False) -> None:
    async with AsyncSessionLocal() as session:
        repo = IngestionTaskRepository(session)
        if running:
            await repo.mark_running(task_id)
        await session.commit()


async def _mark_task_failed(task_id: UUID, error_message: str) -> None:
    async with AsyncSessionLocal() as session:
        repo = IngestionTaskRepository(session)
        await repo.mark_failed(task_id, error_message)
        await session.commit()


async def _mark_task_success(task_id: UUID) -> None:
    async with AsyncSessionLocal() as session:
        repo = IngestionTaskRepository(session)
        await repo.mark_success(task_id)
        await session.commit()


async def _set_task_total(task_id: UUID, total: int) -> None:
    async with AsyncSessionLocal() as session:
        repo = IngestionTaskRepository(session)
        await repo.set_progress_total(task_id, total)
        await session.commit()


async def _increment_task_progress(task_id: UUID, delta: int) -> None:
    async with AsyncSessionLocal() as session:
        repo = IngestionTaskRepository(session)
        await repo.increment_progress(task_id, delta)
        await session.commit()


async def _embed_with_progress(texts: list[str], task_id: UUID) -> list[list[float]]:
    """按 EMBEDDING_BATCH_SIZE 分批 embedding，逐批写入任务进度。

    LangChain `OpenAIEmbeddings.aembed_documents` 内部也会分批，但回调粒度藏在
    SDK 里；这里手动分批是为了让 `progress_done` 跟着每个批次走，前端轮询有连续反馈。
    """
    from app.core.config import settings

    if not texts:
        return []
    embeddings_client = embedder.get_embeddings()
    batch_size = max(1, settings.embedding_batch_size)
    results: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        vectors = await embeddings_client.aembed_documents(batch)
        results.extend(vectors)
        await _increment_task_progress(task_id, len(batch))
    return results


async def _run_ingest(document_id: UUID, task_id: UUID) -> None:
    """首次入库：全量解析 → 切分 → embedding → 写库。"""
    logger.info("ingest start: document_id=%s task_id=%s", document_id, task_id)
    await _mark_task(task_id, running=True)

    try:
        async with AsyncSessionLocal() as session:
            document = await session.get(Document, document_id)
            if document is None:
                logger.warning("document not found, skip ingest: %s", document_id)
                await _mark_task_failed(task_id, "文档不存在")
                return
            object_key = document.cos_object_key
            filename = document.name

        await _set_status(document_id, DocumentStatus.PARSING)
        content = await get_file_service().download(object_key)
        parsed = await parser.parse(filename, content)

        await _set_status(document_id, DocumentStatus.INDEXING)
        chunks = splitter.split(parsed)
        if not chunks:
            raise ValueError("切分后没有任何 chunk，请检查文档内容")

        await _set_task_total(task_id, len(chunks))
        embeddings = await _embed_with_progress(
            [c.page_content for c in chunks], task_id
        )

        async with AsyncSessionLocal() as session:
            chunk_repo = DocumentChunkRepository(session)
            await chunk_repo.bulk_add(
                [
                    _make_chunk(document_id, c, vec)
                    for c, vec in zip(chunks, embeddings, strict=True)
                ]
            )
            await session.commit()

        await compile_document(document_id, publish=True)
        await _mark_task_success(task_id)
        logger.info("ingest done: document_id=%s chunks=%d", document_id, len(chunks))

    except Exception as exc:
        logger.exception("ingest failed: document_id=%s", document_id)
        message = str(exc).strip() or exc.__class__.__name__
        await _set_status(
            document_id, DocumentStatus.FAILED, error_message=message[:500]
        )
        await _mark_task_failed(task_id, message)


async def _run_reindex(document_id: UUID, task_id: UUID) -> None:
    """准备阶段不改线上版本。发布事务同时切换元数据、切片、图谱和任务状态。"""
    await _mark_task(task_id, running=True)
    try:
        async with AsyncSessionLocal() as session:
            doc = await session.get(Document, document_id)
            if not doc:
                raise ValueError("文档已删除")
            base_id.set(doc.library_id)
            staged = doc.pending
            if staged and staged["task"] != str(task_id):
                raise ValueError("任务已被替换")
            if not staged and doc.status != "parsing":
                raise ValueError("无待发布版本")
            key = staged["cos_object_key"] if staged else doc.cos_object_key
            name = staged["name"] if staged else doc.name
            old = await DocumentChunkRepository(session).list_all_by_document(
                document_id
            )
        data = await get_file_service().download(key)
        parts = splitter.split(await parser.parse(name, data))
        if not parts:
            raise ValueError("没有可用的切片")
        # 同内容重复出现时也按顺序一对一复用。
        from collections import defaultdict, deque

        previous = defaultdict(deque)
        for c in old:
            previous[c.content].append(c)
        reuse = []
        fresh = []
        for part in parts:
            queue = previous[part.page_content]
            if queue:
                reuse.append((queue.popleft().id, part))
            else:
                fresh.append(part)
        await _set_task_total(task_id, len(fresh))
        vectors = await _embed_with_progress([p.page_content for p in fresh], task_id)
        inserts = [
            _make_chunk(document_id, p, v) for p, v in zip(fresh, vectors, strict=True)
        ]
        for row in inserts:
            row.id = uuid4()
        facts = await prepare_facts([(r.id, r.content) for r in inserts], name)
        async with AsyncSessionLocal() as session, session.begin():
            await lock(session)
            doc = await session.get(Document, document_id, with_for_update=True)
            if not doc or doc.pending != staged:
                raise ValueError("版本冲突")
            repo = DocumentChunkRepository(session)
            await repo.delete_by_ids(
                [c.id for queue in previous.values() for c in queue]
            )
            for cid, part in reuse:
                row = await session.get(DocumentChunk, cid)
                row.chunk_index = part.metadata["chunk_index"]
                row.page_no = part.metadata.get("page_no")
                row.section_path = part.metadata.get("section_path")
                row.extra_metadata = part.metadata
            await repo.bulk_add(inserts)
            if staged:
                doc.versions = [
                    *doc.versions,
                    {
                        k: getattr(doc, k)
                        for k in (
                            "version",
                            "name",
                            "file_hash",
                            "size",
                            "cos_object_key",
                        )
                    },
                ]
                for k in ("name", "file_hash", "size", "cos_object_key"):
                    setattr(doc, k, staged[k])
                doc.pending = None
            doc.version += 1
            doc.status = "ready"
            doc.error_message = None
            await session.flush()
            await save_facts(session, doc, facts, {c.id for c in inserts})
            await IngestionTaskRepository(session).mark_success(task_id)
    except Exception as exc:
        logger.exception("reindex failed: %s", document_id)
        async with AsyncSessionLocal() as session, session.begin():
            doc = await session.get(Document, document_id, with_for_update=True)
            if doc and doc.pending and doc.pending["task"] == str(task_id):
                doc.pending = None
            elif doc and doc.status == "parsing" and not doc.pending:
                doc.status = "failed"
            await IngestionTaskRepository(session).mark_failed(task_id, str(exc)[:400])


def _make_chunk(
    document_id: UUID, chunk: LangChainDocument, embedding: list[float]
) -> DocumentChunk:
    return DocumentChunk(
        document_id=document_id,
        content=chunk.page_content,
        embedding=embedding,
        page_no=chunk.metadata.get("page_no"),
        section_path=chunk.metadata.get("section_path"),
        chunk_index=chunk.metadata["chunk_index"],
        chunk_hash=chunk.metadata["chunk_hash"],
        extra_metadata=chunk.metadata,
    )


# ---------- 同步入口：供 Celery worker 调用 ----------


# 同一 Worker 内复用事件循环，避免跨循环复用 asyncpg 连接和异步模型客户端。
_runner = asyncio.Runner()


def run_ingest_sync(document_id: UUID, task_id: UUID) -> None:
    _runner.run(_run_ingest(document_id, task_id))


def run_reindex_sync(document_id: UUID, task_id: UUID) -> None:
    _runner.run(_run_reindex(document_id, task_id))

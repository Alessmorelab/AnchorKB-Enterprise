"""旧库升级。仅缺页码的 PDF 重新解析，其余文档复用原有切片。"""

import asyncio
from sqlalchemy import select
from app.db.session import AsyncSessionLocal
from app.db.models import Document, DocumentChunk, IngestionTaskType
from app.db.repositories.ingestion_task_repo import IngestionTaskRepository
from app.ingestion.pipeline import _run_reindex
from app.services.knowledge import compile_document


async def prepare(doc_id):
    async with AsyncSessionLocal() as session, session.begin():
        doc = await session.get(Document, doc_id, with_for_update=True)
        if not doc or doc.status != "ready" or doc.mime_type != "application/pdf":
            return None
        if await session.scalar(
            select(DocumentChunk.id)
            .where(DocumentChunk.document_id == doc_id, DocumentChunk.page_no.is_(None))
            .limit(1)
        ):
            task = await IngestionTaskRepository(session).create(
                doc_id, IngestionTaskType.REINDEX
            )
            doc.status = "parsing"
            return task.id
    return None


async def run():
    async with AsyncSessionLocal() as session:
        ids = (
            await session.scalars(
                select(Document.id)
                .where(Document.status == "ready")
                .order_by(Document.created_at)
            )
        ).all()
    for doc_id in ids:
        task_id = await prepare(doc_id)
        if task_id:
            await _run_reindex(doc_id, task_id)
            async with AsyncSessionLocal() as session:
                task = await IngestionTaskRepository(session).get_by_id(task_id)
                if task.status == "failed":
                    raise RuntimeError(task.error_message)
        else:
            await compile_document(doc_id)
    print(f"已检查 {len(ids)} 份文档")


if __name__ == "__main__":
    asyncio.run(run())

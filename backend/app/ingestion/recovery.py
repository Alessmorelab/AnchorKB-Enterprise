"""回收失联的入库任务，避免 Worker 崩溃后文档永久停在处理中。

运行中的任务每隔几十秒写一次心跳。心跳中断或排队过久即判为失联：
- 首次入库的文档转为失败，用户可重试或删除
- 重建任务撤销待发布版本，原版本继续可用

误判也是安全的：Worker 领取和发布前都会复核任务状态，已被回收的任务无法再写入。
"""

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import and_, func, or_, select

from app.core.config import settings
from app.core.logging import get_logger
from app.db.models import (
    Document,
    DocumentStatus,
    IngestionTask,
    IngestionTaskStatus,
)
from app.db.session import AsyncSessionLocal
from app.services.retention import purge_daily
from app.services.run_liveness import reclaim_interrupted_runs

logger = get_logger(__name__)

STALE_MESSAGE = "处理超时或后台任务中断，请重试"
_BUSY = (DocumentStatus.UPLOADING, DocumentStatus.PARSING, DocumentStatus.INDEXING)


def _stale():
    now = datetime.now(timezone.utc)
    task = IngestionTask
    # 升级前遗留的运行中任务没有心跳，退回开始时间判断
    alive = func.coalesce(task.heartbeat_at, task.started_at, task.created_at)
    return or_(
        and_(
            task.status == IngestionTaskStatus.RUNNING,
            alive < now - timedelta(seconds=settings.ingestion_stale_seconds),
        ),
        and_(
            task.status == IngestionTaskStatus.PENDING,
            task.created_at
            < now - timedelta(seconds=settings.ingestion_queue_timeout_seconds),
        ),
    )


async def _recover(task_id: UUID, document_id: UUID) -> bool:
    async with AsyncSessionLocal() as session, session.begin():
        # 加锁顺序与发布事务一致（先文档后任务），多个 API 进程并行回收也不会重复处理
        doc = await session.get(Document, document_id, with_for_update=True)
        task = await session.scalar(
            select(IngestionTask)
            .where(IngestionTask.id == task_id, _stale())
            .with_for_update()
        )
        if doc is None or task is None:
            return False
        task.finished_at = datetime.now(timezone.utc)
        task.status = IngestionTaskStatus.FAILED
        task.error_message = STALE_MESSAGE
        if doc.pending:
            if doc.pending.get("task") == str(task_id):
                doc.pending = None
        elif doc.status in _BUSY:
            doc.status = DocumentStatus.FAILED
            doc.error_message = STALE_MESSAGE
        return True


async def recover_stale_tasks() -> int:
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(IngestionTask.id, IngestionTask.document_id).where(_stale())
            )
        ).all()
    recovered = 0
    for task_id, document_id in rows:
        if await _recover(task_id, document_id):
            recovered += 1
            logger.warning(
                "stale ingestion task recovered: task=%s document=%s",
                task_id,
                document_id,
            )
    return recovered


async def recovery_loop() -> None:
    """由 API 进程托管。单次失败只记日志，下一轮继续。"""
    while True:
        for job in (recover_stale_tasks, reclaim_interrupted_runs, purge_daily):
            try:
                await job()
            except Exception:
                logger.exception("background recovery failed: %s", job.__name__)
        await asyncio.sleep(settings.ingestion_recovery_interval_seconds)

"""ingestion_tasks 表访问层。

不负责 commit；service 层 / pipeline 控制事务边界。
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import IngestionTask, IngestionTaskStatus, IngestionTaskType


class IngestionTaskRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        document_id: UUID,
        task_type: IngestionTaskType,
    ) -> IngestionTask:
        task = IngestionTask(
            document_id=document_id,
            task_type=task_type,
            status=IngestionTaskStatus.PENDING,
        )
        self.session.add(task)
        await self.session.flush()
        return task

    async def get_by_id(self, task_id: UUID) -> IngestionTask | None:
        return await self.session.get(IngestionTask, task_id)

    async def get_latest_by_document(
        self, document_id: UUID
    ) -> IngestionTask | None:
        """详情页右侧"最近一次任务"卡片用：取 created_at 最新一条。"""
        stmt = (
            select(IngestionTask)
            .where(IngestionTask.document_id == document_id)
            .order_by(IngestionTask.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def latest_by_documents(
        self, document_ids: list[UUID]
    ) -> dict[UUID, IngestionTask]:
        """列表页一次取齐各文档的最近任务。"""
        if not document_ids:
            return {}
        rows = await self.session.scalars(
            select(IngestionTask)
            .where(IngestionTask.document_id.in_(document_ids))
            .distinct(IngestionTask.document_id)
            .order_by(IngestionTask.document_id, IngestionTask.created_at.desc())
        )
        return {task.document_id: task for task in rows}

    async def claim(self, task_id: UUID) -> bool:
        """Worker 领取任务。仅 pending 可领取，已回收或重复投递的任务返回 False。"""
        now = datetime.now(timezone.utc)
        claimed = await self.session.scalar(
            update(IngestionTask)
            .where(
                IngestionTask.id == task_id,
                IngestionTask.status == IngestionTaskStatus.PENDING,
            )
            .values(
                status=IngestionTaskStatus.RUNNING, started_at=now, heartbeat_at=now
            )
            .returning(IngestionTask.id)
        )
        return claimed is not None

    async def heartbeat(self, task_id: UUID) -> None:
        await self.session.execute(
            update(IngestionTask)
            .where(
                IngestionTask.id == task_id,
                IngestionTask.status == IngestionTaskStatus.RUNNING,
            )
            .values(heartbeat_at=datetime.now(timezone.utc))
        )

    async def lock_running(self, task_id: UUID) -> bool:
        """锁定任务并确认仍由当前 Worker 持有。调用前须先锁定所属文档。"""
        task = await self.session.get(IngestionTask, task_id, with_for_update=True)
        return task is not None and task.status == IngestionTaskStatus.RUNNING

    async def mark_success(self, task_id: UUID) -> None:
        task = await self.session.get(IngestionTask, task_id)
        if task is None:
            return
        task.status = IngestionTaskStatus.SUCCESS
        task.finished_at = datetime.now(timezone.utc)
        task.error_message = None

    async def mark_failed(self, task_id: UUID, error_message: str) -> None:
        task = await self.session.get(IngestionTask, task_id)
        if task is None:
            return
        task.status = IngestionTaskStatus.FAILED
        task.finished_at = datetime.now(timezone.utc)
        task.error_message = error_message[:500]

    async def set_progress_total(self, task_id: UUID, total: int) -> None:
        task = await self.session.get(IngestionTask, task_id)
        if task is None:
            return
        task.progress_total = total

    async def increment_progress(self, task_id: UUID, delta: int) -> None:
        task = await self.session.get(IngestionTask, task_id)
        if task is None:
            return
        task.progress_done += delta

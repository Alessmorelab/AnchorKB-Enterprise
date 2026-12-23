"""评测任务在 API 进程内执行，进程退出后不会再有人更新状态。

运行期间在 Redis 中维持一个会过期的标记。标记消失而状态仍是“运行中”，
说明执行它的进程已经退出，由任一 API 进程标为失败，已完成的结果保留。
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import select

from app.core.logging import get_logger
from app.core.redis import get_redis
from app.db.models import EvaluationRun, EvaluationRunStatus, Experiment
from app.db.session import AsyncSessionLocal

logger = get_logger(__name__)

INTERRUPTED_MESSAGE = "服务重启，评测中断。已完成的结果已保留，可重新运行"
_TTL_SECONDS = 90
_REFRESH_SECONDS = 20


def _key(run_id: UUID) -> str:
    return f"rag:run_alive:{run_id}"


async def _refresh(run_id: UUID) -> None:
    while True:
        try:
            await get_redis().set(_key(run_id), "1", ex=_TTL_SECONDS)
        except RedisError:
            logger.warning("run liveness refresh failed: %s", run_id, exc_info=True)
        await asyncio.sleep(_REFRESH_SECONDS)


@asynccontextmanager
async def keep_alive(run_id: UUID) -> AsyncIterator[None]:
    task = asyncio.create_task(_refresh(run_id))
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        with suppress(RedisError):
            await get_redis().delete(_key(run_id))


async def _interrupt(model, run_id: UUID) -> bool:
    async with AsyncSessionLocal() as session, session.begin():
        row = await session.get(model, run_id, with_for_update=True)
        # 加锁后复核，任务可能刚好完成
        if row is None or await get_redis().exists(_key(run_id)):
            return False
        if model is Experiment:
            if row.details.get("status") != "running":
                return False
            row.details = {
                **row.details,
                "status": "failed",
                "error": INTERRUPTED_MESSAGE,
            }
        else:
            if row.status != EvaluationRunStatus.RUNNING:
                return False
            row.status = EvaluationRunStatus.FAILED
            row.error_message = INTERRUPTED_MESSAGE
            row.finished_at = datetime.now(timezone.utc)
        return True


async def reclaim_interrupted_runs() -> int:
    # 刚创建的任务可能还没来得及写标记
    before = datetime.now(timezone.utc) - timedelta(seconds=_TTL_SECONDS)
    async with AsyncSessionLocal() as session:
        experiments = await session.scalars(
            select(Experiment.id).where(
                Experiment.details["status"].astext == "running",
                Experiment.created_at < before,
            )
        )
        runs = await session.scalars(
            select(EvaluationRun.id).where(
                EvaluationRun.status == EvaluationRunStatus.RUNNING,
                EvaluationRun.created_at < before,
            )
        )
        candidates = [(Experiment, i) for i in experiments]
        candidates += [(EvaluationRun, i) for i in runs]
    count = 0
    for model, run_id in candidates:
        if await _interrupt(model, run_id):
            count += 1
            logger.warning("interrupted run reclaimed: %s %s", model.__name__, run_id)
    return count

"""按配置清理过期数据。所有保留天数默认为 0，即不清理。"""

import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from app.core.config import settings
from app.core.logging import get_logger
from app.db.models import AuditLog, Conversation, QueryTrace
from app.db.session import AsyncSessionLocal

logger = get_logger(__name__)

_INTERVAL_SECONDS = 24 * 3600
_BATCH = 1000
_last_run: float | None = None


async def _purge(model, column, days: int) -> int:
    """分批删除，每批单独提交，避免长事务阻塞正常读写。"""
    if days <= 0:
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=days)
    removed = 0
    while True:
        async with AsyncSessionLocal() as session, session.begin():
            result = await session.execute(
                delete(model).where(
                    model.id.in_(select(model.id).where(column < cutoff).limit(_BATCH))
                )
            )
        removed += result.rowcount
        if result.rowcount < _BATCH:
            return removed


async def purge_expired() -> dict[str, int]:
    removed = dict(
        conversations=await _purge(
            Conversation, Conversation.updated_at, settings.conversation_retention_days
        ),
        traces=await _purge(
            QueryTrace, QueryTrace.created_at, settings.trace_retention_days
        ),
        audit=await _purge(
            AuditLog, AuditLog.created_at, settings.audit_retention_days
        ),
    )
    if any(removed.values()):
        logger.info("expired data removed: %s", removed)
    return removed


async def purge_daily() -> None:
    """由后台循环频繁调用，每天只真正执行一次。"""
    global _last_run
    now = time.monotonic()
    if _last_run is not None and now - _last_run < _INTERVAL_SECONDS:
        return
    _last_run = now
    await purge_expired()

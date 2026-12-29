"""系统状态与上线检查。供管理员页面和容器探活使用。"""

import asyncio
import shutil
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.celery_app import celery_app
from app.core.config import settings
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.db.models import IngestionTask, IngestionTaskStatus, User
from app.db.repositories.user_repo import UserRepository
from app.storage.cos_client import get_cos_client
from app.storage.local import LocalStorage

logger = get_logger(__name__)

_PROBE_SECONDS = 3
_WEAK_PASSWORDS = {"", "rag", "postgres", "password", "123456"}


async def _probe(name: str, check) -> dict:
    """单项检查失败或超时只影响自己。具体原因写入日志，不返回给页面。"""
    start = time.perf_counter()
    try:
        async with asyncio.timeout(_PROBE_SECONDS):
            detail = await check()
        state = "ok"
    except Exception:
        logger.warning("probe failed: %s", name, exc_info=True)
        detail, state = "连接失败", "error"
    return dict(
        name=name,
        state=state,
        detail=detail,
        ms=round((time.perf_counter() - start) * 1000),
    )


async def database_ok(session: AsyncSession) -> str:
    size = await session.scalar(
        text("SELECT pg_size_pretty(pg_database_size(current_database()))")
    )
    return f"已用 {size}"


async def redis_ok() -> str:
    info = await get_redis().info("memory")
    return f"已用 {info['used_memory_human']}"


async def worker_ok() -> str:
    replies = await asyncio.to_thread(celery_app.control.ping, timeout=1.5)
    if not replies:
        raise RuntimeError("no worker replied")
    return f"{len(replies)} 个在线"


def _disk():
    root = LocalStorage().root
    root.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(root)


async def storage_ok() -> str:
    if not settings.disk_storage:
        if not await get_cos_client().ping():
            raise RuntimeError("bucket unavailable")
        return "腾讯云 COS"
    usage = _disk()
    return f"本机磁盘，剩余 {usage.free / 1024**3:.0f} GB"


# 容器频繁探活，容量统计仅在管理员打开状态页时执行。
async def _database_ready(session: AsyncSession) -> None:
    if await session.scalar(text("SELECT 1")) != 1:
        raise RuntimeError("unexpected database response")


async def _redis_ready() -> None:
    if not await get_redis().ping():
        raise RuntimeError("unexpected Redis response")


async def ready(session: AsyncSession) -> bool:
    """能否接收请求。Worker 离线时问答仍可用，因此不影响就绪状态。"""
    results = await asyncio.gather(
        _probe("数据库", lambda: _database_ready(session)), _probe("Redis", _redis_ready)
    )
    return all(r["state"] == "ok" for r in results)


def _check(name: str, ok: bool, good: str, bad: str) -> dict:
    return dict(name=name, ok=ok, detail=good if ok else bad)


async def _checklist(session: AsyncSession, *, https: bool) -> list[dict]:
    admins = await UserRepository(session).count_active_admins()
    await session.rollback()  # 释放计数时加的行锁
    password = urlsplit(settings.database_url).password or ""
    free = True
    if settings.disk_storage:
        usage = _disk()
        free = usage.free > max(5 * 1024**3, usage.total * 0.1)
    return [
        _check(
            "HTTPS",
            https,
            "当前通过 HTTPS 访问",
            "当前是 HTTP，密码和文档会明文传输。对外开放前请配置证书",
        ),
        _check(
            "数据库密码",
            password not in _WEAK_PASSWORDS,
            "已更换默认密码",
            "仍在使用默认密码，请修改 POSTGRES_PASSWORD",
        ),
        _check(
            "备用管理员",
            admins >= 2,
            f"有 {admins} 个启用中的管理员",
            "只有一个管理员，忘记密码时无人可以重置",
        ),
        _check(
            "模型服务",
            bool(settings.local_mode or settings.chat_api_key),
            "离线模式" if settings.local_mode else settings.chat_model,
            "未配置 CHAT_API_KEY，无法回答问题",
        ),
        _check(
            "回答核验",
            settings.verify_answer_enabled or settings.local_mode,
            "回答发布前会核对原文",
            "已关闭，回答可能与原文不符",
        ),
        _check(
            "费用控制",
            settings.daily_question_limit > 0 or settings.local_mode,
            f"每人每天最多 {settings.daily_question_limit} 次提问",
            "未设置每日提问上限，可用 DAILY_QUESTION_LIMIT 控制模型费用",
        ),
        _check("磁盘空间", free, "空间充足", "剩余空间不足，请清理或扩容"),
    ]


async def overview(session: AsyncSession, *, https: bool) -> dict:
    components = [
        await _probe("数据库", lambda: database_ok(session)),
        *await asyncio.gather(
            _probe("Redis", redis_ok),
            _probe("文档处理", worker_ok),
            _probe("文件存储", storage_ok),
        ),
    ]
    day = datetime.now(UTC) - timedelta(days=1)
    waiting, running, failed = (
        await session.execute(
            select(
                func.count().filter(
                    IngestionTask.status == IngestionTaskStatus.PENDING
                ),
                func.count().filter(
                    IngestionTask.status == IngestionTaskStatus.RUNNING
                ),
                func.count().filter(
                    IngestionTask.status == IngestionTaskStatus.FAILED,
                    IngestionTask.created_at >= day,
                ),
            )
        )
    ).one()
    return dict(
        components=components,
        queue=dict(waiting=waiting, running=running, failed_today=failed),
        checks=await _checklist(session, https=https),
        users=await session.scalar(select(func.count(User.id))),
        schema_version=await session.scalar(text("SELECT version_num FROM alembic_version")),
        retention=dict(
            conversations=settings.conversation_retention_days,
            traces=settings.trace_retention_days,
            audit=settings.audit_retention_days,
        ),
    )

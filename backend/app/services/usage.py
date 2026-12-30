"""问答用量统计。全部在数据库中聚合，提问再多也不会截断或读入大量明细。"""

from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Date, Float, Integer, and_, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.core.scope import base_id
from app.core.telemetry import observe_question
from app.db.models import QueryTrace, User
from app.db.session import AsyncSessionLocal

logger = get_logger(__name__)

_P = QueryTrace.payload


async def save_trace(user_id: UUID, record: dict) -> None:
    """统计写入失败只记日志，不能让已经生成的回答跟着失败。"""
    observe_question(record)
    try:
        async with AsyncSessionLocal() as session:
            session.add(QueryTrace(user_id=user_id, payload=record))
            await session.commit()
    except Exception:
        logger.exception("query trace not saved")


def _number(key: str):
    return cast(_P[key].astext, Float)


_TOKENS = _number("input") + _number("output")
_OK = _P["status"].astext == "ok"
_REFUSED = and_(_OK, _P["refused"].astext == "true")


def _count(condition):
    return func.count(case((condition, 1)))


def _scope(since: datetime, user_id: UUID | None) -> list:
    where = [QueryTrace.library_id == base_id.get(), QueryTrace.created_at >= since]
    if user_id is not None:
        where.append(QueryTrace.user_id == user_id)
    return where


def day_start(days_ago: int = 0) -> datetime:
    """业务时区的零点。按 UTC 切分会把早上八点前的提问算进前一天。"""
    now = datetime.now(ZoneInfo(settings.business_timezone))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return (midnight - timedelta(days=days_ago)).astimezone(UTC)


async def summary(
    session: AsyncSession, *, days: int, user_id: UUID | None = None
) -> dict:
    """最近 days 天（含今天）的总量、每日趋势与分位耗时。"""
    since = day_start(days - 1)
    where = _scope(since, user_id)
    latency = case((_OK, _number("latency")))
    row = (
        await session.execute(
            select(
                func.count(),
                _count(_OK),
                _count(_REFUSED),
                _count(_P["cache"].astext == "true"),
                func.coalesce(func.sum(_TOKENS), 0),
                func.sum(_number("cost")),
                func.avg(latency),
                func.percentile_cont(0.95).within_group(latency.asc()),
            ).where(*where)
        )
    ).one()
    requests, completed, refused, cached, tokens, cost, average, p95 = row

    day = cast(func.timezone(settings.business_timezone, QueryTrace.created_at), Date)
    by_day = {
        d: (count, used)
        for d, count, used in await session.execute(
            select(day, func.count(), func.coalesce(func.sum(_TOKENS), 0))
            .where(*where)
            .group_by(day)
        )
    }
    today = datetime.now(ZoneInfo(settings.business_timezone)).date()
    daily = []
    for back in reversed(range(days)):
        date = today - timedelta(days=back)
        count, used = by_day.get(date, (0, 0))
        daily.append(dict(date=date.isoformat(), count=count, tokens=int(used)))
    return dict(
        requests=requests,
        completed=completed,
        failures=requests - completed,
        refused=refused,
        cache=cached,
        tokens=int(tokens),
        costs=cost,
        latency=round(average) if average is not None else None,
        p95=round(p95) if p95 is not None else None,
        daily=daily,
    )


async def by_mode(
    session: AsyncSession, *, days: int, user_id: UUID | None = None
) -> list[dict]:
    """各检索方式的提问数和平均耗时，从多到少。"""
    mode = _P["mode"].astext
    rows = await session.execute(
        select(mode, func.count(), func.avg(case((_OK, _number("latency")))))
        .where(*_scope(day_start(days - 1), user_id), mode.isnot(None))
        .group_by(mode)
        .order_by(func.count().desc(), mode)
    )
    return [
        dict(mode=m, count=n, latency=round(avg) if avg is not None else None)
        for m, n, avg in rows
    ]


async def by_user(session: AsyncSession, *, days: int, limit: int = 100) -> list[dict]:
    rows = await session.execute(
        select(
            QueryTrace.user_id,
            User.username,
            User.display_name,
            func.count().label("questions"),
            _count(_REFUSED),
            cast(func.coalesce(func.sum(_TOKENS), 0), Integer),
            func.sum(_number("cost")),
            func.max(QueryTrace.created_at),
        )
        .outerjoin(User, User.id == QueryTrace.user_id)
        .where(*_scope(day_start(days - 1), None))
        .group_by(QueryTrace.user_id, User.username, User.display_name)
        .order_by(func.count().desc())
        .limit(limit)
    )
    return [
        dict(
            user_id=uid,
            username=username,
            display_name=name or "已删除的用户",
            questions=questions,
            refused=refused,
            tokens=tokens,
            cost=cost,
            last_at=last,
        )
        for uid, username, name, questions, refused, tokens, cost, last in rows
    ]

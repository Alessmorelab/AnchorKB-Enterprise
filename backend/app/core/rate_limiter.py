"""滑动窗口限流。

算法：Redis Sorted Set + pipeline 原子化
- 每个 key 一份用户的请求时间戳集合（score=now，member=uuid 保证不重复）
- 写之前先 zremrangebyscore 清掉过期时间戳
- zcard 拿到当前窗口内请求数
- zadd 把本次请求时间戳加入集合
- expire 给 key 续 window 秒 TTL，避免冷用户的 key 永驻 Redis

不引入 slowapi / fastapi-limiter 等装饰器库：滑动窗口逻辑在模块内自包含，
基于 redis-py 实现，便于阅读与调试。
"""

import hashlib
import time
from datetime import datetime
from functools import lru_cache
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from redis.exceptions import RedisError

from app.core.config import settings
from app.core.exceptions import QuotaExceededError, RateLimitedError
from app.core.logging import get_logger
from app.core.redis import get_redis

logger = get_logger(__name__)

# 限流窗口固定 60 秒，配合 RATE_LIMIT_PER_MINUTE 形成"每分钟 N 次"语义
_WINDOW_SECONDS = 60


class RateLimiter:
    """滑动窗口限流器（每 identity 维度独立）。"""

    def __init__(self) -> None:
        self._redis = get_redis()

    async def check(
        self, identity: str, *, limit: int | None = None, message: str | None = None
    ) -> None:
        """命中阈值时抛 RateLimitedError；未命中静默返回。

        limit 默认使用 RATE_LIMIT_PER_MINUTE。
        """
        now = time.time()
        key = f"rag:rate_limit:{identity}"
        async with self._redis.pipeline(transaction=True) as pipe:
            await pipe.zremrangebyscore(key, 0, now - _WINDOW_SECONDS)
            await pipe.zcard(key)
            await pipe.zadd(key, {str(uuid4()): now})
            await pipe.expire(key, _WINDOW_SECONDS)
            _, count, *_ = await pipe.execute()
        limit = limit or settings.rate_limit_per_minute
        # zcard 取的是 zadd 之前的计数，所以 count >= limit 即代表本次会越界
        if int(count) >= limit:
            logger.warning(
                "rate limit exceeded: identity=%s count=%s limit=%s",
                identity,
                count,
                limit,
            )
            raise RateLimitedError(
                message or f"请求过于频繁，每分钟最多 {limit} 次，请稍后再试"
            )

    async def reset(self, identity: str) -> None:
        await self._redis.delete(f"rag:rate_limit:{identity}")


@lru_cache(maxsize=1)
def get_rate_limiter() -> RateLimiter:
    return RateLimiter()


def _login_identity(username: str, client_ip: str) -> str:
    # 用户名来自未登录请求，取摘要避免超长或特殊字符进入 Redis key
    digest = hashlib.sha256(username.strip().casefold().encode()).hexdigest()[:24]
    return f"login:{client_ip}:{digest}"


async def guard_login(username: str, client_ip: str) -> None:
    """登录防爆破。先计数后验密码，并发尝试也无法绕过。

    按“来源 + 用户名”限制单个账号，按来源限制撞库。不按用户名全局锁定，
    否则任何人都能把管理员锁在门外。Redis 故障时放行，避免所有人无法登录。
    """
    if not settings.rate_limit_enabled:
        return
    limit = settings.login_rate_limit_per_minute
    message = "登录尝试过于频繁，请一分钟后再试"
    try:
        limiter = get_rate_limiter()
        await limiter.check(f"login:{client_ip}", limit=limit * 5, message=message)
        await limiter.check(
            _login_identity(username, client_ip), limit=limit, message=message
        )
    except RedisError:
        logger.exception("login rate limit unavailable, allow")


async def clear_login_attempts(username: str, client_ip: str) -> None:
    """登录成功后清除该账号的计数，输错几次后仍能正常使用。"""
    if not settings.rate_limit_enabled:
        return
    try:
        await get_rate_limiter().reset(_login_identity(username, client_ip))
    except RedisError:
        logger.warning("login rate limit reset failed", exc_info=True)


async def guard_password_change(user_id: UUID) -> None:
    """登录令牌泄露后，防止对方在改密接口上反复试探原密码。"""
    if not settings.rate_limit_enabled:
        return
    try:
        await get_rate_limiter().check(
            f"password:{user_id}",
            limit=settings.login_rate_limit_per_minute,
            message="尝试过于频繁，请一分钟后再试",
        )
    except RedisError:
        logger.exception("password rate limit unavailable, allow")


def _quota_key(user_id: UUID) -> str:
    today = datetime.now(ZoneInfo(settings.business_timezone)).date().isoformat()
    return f"rag:quota:{today}:{user_id}"


async def spend_daily_question(user_id: UUID) -> None:
    """计入一次提问。超过每日上限时拒绝，被拒绝的提问不计数。

    Redis 故障时放行：短时间没有配额限制，好过所有人无法提问。
    """
    limit = settings.daily_question_limit
    if not limit:
        return
    key = _quota_key(user_id)
    try:
        redis = get_redis()
        async with redis.pipeline(transaction=True) as pipe:
            await pipe.incr(key)
            await pipe.expire(key, 2 * 86400)
            used, _ = await pipe.execute()
        if int(used) <= limit:
            return
        await redis.decr(key)
    except RedisError:
        logger.exception("question quota unavailable, allow")
        return
    raise QuotaExceededError(f"今天的 {limit} 次提问已用完，明天零点后恢复")


async def daily_questions_used(user_id: UUID) -> int:
    try:
        return int(await get_redis().get(_quota_key(user_id)) or 0)
    except RedisError:
        return 0

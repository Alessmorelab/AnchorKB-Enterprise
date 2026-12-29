"""统一解析访问凭证，REST 与 MCP 共用，两处的规则不会走样。

支持两种 Bearer 凭证：
- 页面登录签发的 JWT，携带令牌版本号，改密或强制下线后立即失效
- 用户自建的 API 密钥（akb_ 开头），供 MCP 客户端和脚本长期使用
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, UnauthorizedError, ValidationError
from app.core.scope import actor, credential, credential_key_id
from app.core.security import decode_access_token
from app.db.models import ApiKey, User, UserStatus
from app.services import audit

KEY_PREFIX = "akb_"
MAX_KEYS_PER_USER = 20


def _digest(token: str) -> str:
    # 密钥是 256 位随机数，无法穷举，不需要 bcrypt 这类慢哈希
    return hashlib.sha256(token.encode()).hexdigest()


def parse_bearer(authorization: str | None) -> str:
    if not authorization:
        raise UnauthorizedError("请先登录")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise UnauthorizedError("无效的访问凭证")
    return token


def _unexpired(now: datetime):
    return or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > now)


async def _by_key(session: AsyncSession, token: str) -> User:
    now = datetime.now(UTC)
    key = await session.scalar(
        select(ApiKey).where(
            ApiKey.key_hash == _digest(token),
            _unexpired(now),
        )
    )
    if key is None:
        raise UnauthorizedError("API 密钥无效、已过期或已撤销")
    # 每分钟最多更新一次，避免每次调用都写库
    await session.execute(
        update(ApiKey)
        .where(
            ApiKey.id == key.id,
            or_(
                ApiKey.last_used_at.is_(None),
                ApiKey.last_used_at < now - timedelta(minutes=1),
            ),
        )
        .values(last_used_at=now)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    credential_key_id.set(key.id)
    return await session.get(User, key.user_id)


async def _by_session(session: AsyncSession, token: str) -> User:
    subject, version = decode_access_token(token)
    try:
        user_id = UUID(subject)
    except ValueError as exc:
        raise UnauthorizedError("无效的访问凭证") from exc
    user = await session.get(User, user_id)
    if user is not None and user.token_version != version:
        raise UnauthorizedError("登录状态已失效，请重新登录")
    return user


async def resolve_user(session: AsyncSession, authorization: str | None) -> User:
    """返回启用中的用户，并记下凭证类型和操作人。"""
    credential_key_id.set(None)
    token = parse_bearer(authorization)
    is_key = token.startswith(KEY_PREFIX)
    user = await (_by_key if is_key else _by_session)(session, token)
    if user is None:
        raise UnauthorizedError("用户不存在或已被删除")
    if user.status != UserStatus.ACTIVE:
        raise UnauthorizedError("账号已被停用")
    credential.set("key" if is_key else "session")
    actor.set(user)
    return user


async def live_user(
    session: AsyncSession, uid: UUID, token_version: int, key_id: UUID | None
) -> User | None:
    """在新事务中复核本次请求所用凭证，不重复更新密钥使用时间。"""
    stmt = select(User).where(
        User.id == uid,
        User.status == UserStatus.ACTIVE,
        User.must_change_password.is_(False),
    )
    if key_id is None:
        stmt = stmt.where(User.token_version == token_version)
    else:
        stmt = stmt.join(ApiKey, ApiKey.user_id == User.id).where(
            ApiKey.id == key_id, _unexpired(datetime.now(UTC))
        )
    return await session.scalar(stmt)


async def list_keys(session: AsyncSession, user_id: UUID) -> list[ApiKey]:
    return list(
        await session.scalars(
            select(ApiKey)
            .where(ApiKey.user_id == user_id)
            .order_by(ApiKey.created_at.desc())
        )
    )


async def create_key(
    session: AsyncSession, user: User, *, name: str, days: int | None
) -> tuple[ApiKey, str]:
    name = name.strip()
    if not name:
        raise ValidationError("请填写密钥名称")
    # 锁住用户行，并发创建也不会超过上限
    await session.execute(select(User.id).where(User.id == user.id).with_for_update())
    count = await session.scalar(
        select(func.count(ApiKey.id)).where(ApiKey.user_id == user.id)
    )
    if count >= MAX_KEYS_PER_USER:
        raise ValidationError(f"每人最多保留 {MAX_KEYS_PER_USER} 个密钥，请先撤销不用的")
    token = KEY_PREFIX + secrets.token_urlsafe(32)
    key = ApiKey(
        user_id=user.id,
        name=name,
        prefix=token[:10],
        key_hash=_digest(token),
        expires_at=datetime.now(UTC) + timedelta(days=days) if days else None,
    )
    session.add(key)
    await session.flush()
    audit.record(session, "api_key.create", target_id=key.id, target_name=name)
    await session.commit()
    return key, token


async def revoke_key(session: AsyncSession, user_id: UUID, key_id: UUID) -> None:
    key = await session.get(ApiKey, key_id)
    if key is None or key.user_id != user_id:
        raise NotFoundError("密钥不存在")
    audit.record(session, "api_key.revoke", target_id=key.id, target_name=key.name)
    await session.delete(key)
    await session.commit()

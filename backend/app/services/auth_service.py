"""认证 service：登录校验 + 签发 token。"""

import asyncio
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.core.security import (
    check_password,
    create_access_token,
    hash_password,
    verify_password,
)
from app.db.models import User, UserStatus
from app.db.repositories.user_repo import UserRepository
from app.services import audit


@lru_cache(maxsize=1)
def _placeholder_hash() -> str:
    return hash_password("placeholder-for-unknown-user")


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.user_repo = UserRepository(session)

    async def authenticate(self, username: str, password: str) -> User | None:
        """登录校验。

        - 用户名不存在 / 密码不对 / 账号禁用 → 统一返回 None
        - 不区分"用户不存在"与"密码不对"避免侧信道枚举用户名
        - 用户不存在或已禁用时同样执行一次哈希，响应时间不暴露账号状态
        - bcrypt 约需 200ms，放到线程中执行，避免登录时阻塞其他请求
        - 路由层把 None 统一翻译成 UnauthorizedError("用户名或密码错误")
        """
        user = await self.user_repo.get_by_username(username)
        await self.session.commit()  # 计算哈希期间不占用数据库连接
        active = user is not None and user.status == UserStatus.ACTIVE
        stored = (
            user.password_hash if active else await asyncio.to_thread(_placeholder_hash)
        )
        matched = await asyncio.to_thread(verify_password, password, stored)
        if not (active and matched):
            audit.record(
                self.session,
                "auth.login_failed",
                target_id=user.id if user else None,
                actor_name=username.strip() or "（空）",
                reason="账号已停用" if user and not active else "用户名或密码错误",
            )
            await self.session.commit()
            return None
        user.last_login_at = datetime.now(UTC)
        audit.record(self.session, "auth.login", as_user=user)
        await self.session.commit()
        # updated_at 由数据库生成，提交后须重新读取
        await self.session.refresh(user)
        return user

    async def change_password(self, user: User, current: str, new: str) -> None:
        check_password(new)
        if not await asyncio.to_thread(verify_password, current, user.password_hash):
            raise ValidationError("当前密码不正确")
        if new == current:
            raise ValidationError("新密码不能与当前密码相同")
        user.password_hash = await asyncio.to_thread(hash_password, new)
        user.must_change_password = False
        user.token_version = User.token_version + 1
        audit.record(self.session, "auth.password_change")
        await self.session.commit()
        await self.session.refresh(user)

    async def revoke_sessions(self, user: User) -> None:
        user.token_version = User.token_version + 1
        audit.record(self.session, "auth.sessions_revoke")
        await self.session.commit()
        await self.session.refresh(user)

    @staticmethod
    def issue_token(user: User) -> str:
        return create_access_token(str(user.id), user.token_version)

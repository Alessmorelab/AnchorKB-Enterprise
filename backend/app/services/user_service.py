"""用户管理 service（admin 专用）：CRUD + 重置密码 + 分配角色。"""

import asyncio
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.security import check_password, hash_password
from app.db.models import ApiKey, User, UserStatus
from app.db.repositories.role_repo import RoleRepository
from app.db.repositories.user_repo import UserRepository
from app.services import audit
from app.services.permission_service import ADMIN_ROLE_NAME, is_admin


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.user_repo = UserRepository(session)
        self.role_repo = RoleRepository(session)

    async def list_users(
        self, page: int, page_size: int, query: str | None = None
    ) -> tuple[list[User], int]:
        return await self.user_repo.list_paginated(page, page_size, query)

    async def _keep_one_admin(self, user: User) -> None:
        """停用、删除或移除角色之前调用，避免系统失去最后一个管理员。"""
        if user.status != UserStatus.ACTIVE or not is_admin(user):
            return
        if await self.user_repo.count_active_admins() <= 1:
            raise ValidationError("至少保留一个启用中的管理员")

    def _log(self, action: str, user: User, **detail) -> None:
        audit.record(
            self.session, action, target_id=user.id, target_name=user.username, **detail
        )

    async def get_user(self, user_id: UUID) -> User:
        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            raise NotFoundError("用户不存在")
        return user

    async def create_user(
        self,
        *,
        username: str,
        password: str,
        display_name: str,
        role_ids: Sequence[UUID] | None = None,
        must_change_password: bool = True,
    ) -> User:
        username = username.strip()
        display_name = display_name.strip() or username
        if not username:
            raise ValidationError("用户名不能为空")
        check_password(password)
        existing = await self.user_repo.get_by_username(username)
        if existing is not None:
            raise ConflictError(f"用户名 {username} 已存在")

        user = User(
            username=username,
            password_hash=await asyncio.to_thread(hash_password, password),
            display_name=display_name,
            status=UserStatus.ACTIVE,
            must_change_password=must_change_password,
        )
        user.roles = await self.role_repo.get_many(list(role_ids or []))
        await self.user_repo.add(user)
        audit.record(
            self.session,
            "user.create",
            target_id=user.id,
            target_name=username,
            roles="、".join(r.name for r in user.roles),
        )
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def update_user(
        self,
        user_id: UUID,
        *,
        display_name: str | None = None,
        status: UserStatus | None = None,
        password: str | None = None,
    ) -> User:
        user = await self.get_user(user_id)
        if display_name is not None:
            display_name = display_name.strip()
            if not display_name:
                raise ValidationError("昵称不能为空")
            if display_name != user.display_name:
                self._log("user.update", user, name=display_name)
            user.display_name = display_name
        if status is not None and status != user.status:
            if status == UserStatus.DISABLED:
                await self._keep_one_admin(user)
            user.status = status
            self._log(
                "user.enable" if status == UserStatus.ACTIVE else "user.disable", user
            )
        if password is not None:
            check_password(password)
            user.password_hash = await asyncio.to_thread(hash_password, password)
            # 重置常用于账号被盗：旧登录和 API 密钥一并作废，且只能先设新密码
            user.token_version = User.token_version + 1
            user.must_change_password = True
            await self.session.execute(delete(ApiKey).where(ApiKey.user_id == user.id))
            self._log("user.password_reset", user)
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def set_roles(self, user_id: UUID, role_ids: Sequence[UUID]) -> User:
        user = await self.get_user(user_id)
        roles = await self.role_repo.get_many(list(role_ids))
        if not any(r.name == ADMIN_ROLE_NAME for r in roles):
            await self._keep_one_admin(user)
        before = "、".join(sorted(r.name for r in user.roles))
        after = "、".join(sorted(r.name for r in roles))
        if before != after:
            self._log("user.roles", user, before=before, after=after)
        await self.user_repo.set_roles(user, roles)
        await self.session.commit()
        await self.session.refresh(user)
        return user

    async def delete_user(self, user_id: UUID) -> None:
        user = await self.get_user(user_id)
        await self._keep_one_admin(user)
        self._log("user.delete", user)
        await self.user_repo.delete(user)
        await self.session.commit()

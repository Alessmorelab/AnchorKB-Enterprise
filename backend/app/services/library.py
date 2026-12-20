from sqlalchemy import select
from app.core.scope import base_id, access
from app.db.models import Library, Membership
from app.core.exceptions import PermissionDeniedError
from app.services.permission_service import is_admin


async def authorize(session, user, library_id):
    library = await session.scalar(
        select(Library).where(Library.id == library_id, Library.archived.is_(False))
    )
    if library is None:
        raise PermissionDeniedError("知识库不可用")
    membership = await session.get(Membership, (library_id, user.id))
    role = (
        "owner"
        if is_admin(user)
        else membership.role
        if membership
        else "reader"
        if library_id == 1
        else None
    )
    if role is None:
        raise PermissionDeniedError("你没有此知识库的访问权限")
    base_id.set(library_id)
    access.set(role)
    return role


async def still_allowed(uid, original_tags, ids):
    """使用新事务检查权限，避免当前请求的 ORM 身份映射缓存旧角色。"""
    from app.db.session import AsyncSessionLocal
    from app.db.models import User
    from app.db.repositories.chunk_repo import DocumentChunkRepository
    from app.services.permission_service import compute_user_permission_tags

    async with AsyncSessionLocal() as session:
        user = await session.get(User, uid)
        if (
            not user
            or user.status != "active"
            or compute_user_permission_tags(user) != original_tags
        ):
            return False
        try:
            await authorize(session, user, base_id.get())
        except PermissionDeniedError:
            return False
        return not ids or await DocumentChunkRepository(session).all_visible(
            ids, original_tags
        )

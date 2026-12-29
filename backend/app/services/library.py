from uuid import UUID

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


def citation_quotes(citations: list[dict]) -> dict[UUID, str] | None:
    """没有引用时返回空字典，缺少定位信息或同一片段的快照冲突时拒绝输出。"""
    quotes: dict[UUID, str] = {}
    for citation in citations:
        try:
            cid = UUID(str(citation.get("chunk_id")))
        except ValueError:
            return None
        quote = citation.get("quote")
        if not isinstance(quote, str) or not quote or quotes.get(cid, quote) != quote:
            return None
        quotes[cid] = quote
    return quotes


async def still_allowed(
    uid: UUID,
    original_tags: list[str],
    ids: dict[UUID, str] | set[UUID] | None,
    token_version: int,
    key_id: UUID | None,
) -> bool:
    """使用新事务检查权限，避免当前请求的 ORM 身份映射缓存旧角色。"""
    from app.db.session import AsyncSessionLocal
    from app.services.credentials import live_user
    from app.db.repositories.chunk_repo import DocumentChunkRepository
    from app.services.permission_service import compute_user_permission_tags

    if ids is None:
        return False
    async with AsyncSessionLocal() as session:
        user = await live_user(session, uid, token_version, key_id)
        if not user or compute_user_permission_tags(user) != original_tags:
            return False
        try:
            await authorize(session, user, base_id.get())
        except PermissionDeniedError:
            return False
        return not ids or await DocumentChunkRepository(session).all_visible(
            ids, original_tags
        )

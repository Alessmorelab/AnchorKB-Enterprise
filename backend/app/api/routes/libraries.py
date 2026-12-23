from uuid import UUID
from typing import Literal
from fastapi import APIRouter
from sqlalchemy import select
from pydantic import BaseModel, Field
from app.api.deps import CurrentUser, CurrentAdmin, DbSession
from app.core.exceptions import ConflictError, PermissionDeniedError, NotFoundError
from app.db.models import Library, Membership, User
from app.services import audit
from app.services.library import authorize
from app.services.permission_service import is_admin

router = APIRouter(prefix="/libraries", tags=["libraries"])


class NewLibrary(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class Grant(BaseModel):
    username: str
    role: Literal["owner", "manager", "editor", "reader"]


@router.get("")
async def libraries(user: CurrentUser, session: DbSession):
    roles = dict(
        (
            await session.execute(
                select(Membership.library_id, Membership.role).where(
                    Membership.user_id == user.id
                )
            )
        ).all()
    )
    items = await session.scalars(select(Library).order_by(Library.id))
    return [
        dict(
            id=k.id,
            name=k.name,
            archived=k.archived,
            role="owner" if is_admin(user) else roles.get(k.id, "reader"),
        )
        for k in items
        if is_admin(user) or (not k.archived and (k.id == 1 or k.id in roles))
    ]


@router.post("")
async def create(payload: NewLibrary, admin: CurrentAdmin, session: DbSession):
    name = payload.name.strip()
    if not name or await session.scalar(select(Library.id).where(Library.name == name)):
        raise ConflictError("名称为空或已存在")
    k = Library(name=name)
    session.add(k)
    await session.flush()
    session.add(Membership(library_id=k.id, user_id=admin.id, role="owner"))
    audit.record(session, "library.create", library_id=k.id, target_id=k.id, target_name=name)
    await session.commit()
    return {"id": k.id}


@router.delete("/{kid}")
async def archive(
    kid: int, admin: CurrentAdmin, session: DbSession, restore: bool = False
):
    k = await session.get(Library, kid)
    if not k or kid == 1:
        raise ConflictError("默认库不可删除或库不存在")
    k.archived = not restore
    audit.record(
        session,
        "library.restore" if restore else "library.archive",
        library_id=kid,
        target_id=kid,
        target_name=k.name,
    )
    await session.commit()
    return {"archived": k.archived}


async def manage(session, user, kid):
    role = await authorize(session, user, kid)
    if role not in ("owner", "manager"):
        raise PermissionDeniedError()
    return role


@router.get("/{kid}/members")
async def members(kid: int, user: CurrentUser, session: DbSession):
    await manage(session, user, kid)
    rows = await session.execute(
        select(Membership, User)
        .join(User, Membership.user_id == User.id)
        .where(Membership.library_id == kid)
    )
    return [dict(user_id=u.id, username=u.username, role=m.role) for m, u in rows]


@router.put("/{kid}/members")
async def grant(kid: int, payload: Grant, user: CurrentUser, session: DbSession):
    role = await manage(session, user, kid)
    target = await session.scalar(select(User).where(User.username == payload.username))
    if not target:
        raise NotFoundError("请先创建用户")
    old = await session.get(Membership, (kid, target.id))
    if role != "owner" and (
        payload.role in ("owner", "manager") or old and old.role in ("owner", "manager")
    ):
        raise PermissionDeniedError()
    old_role = old.role if old else None
    await session.merge(
        Membership(library_id=kid, user_id=target.id, role=payload.role)
    )
    audit.record(
        session,
        "library.member",
        library_id=kid,
        target_id=target.id,
        target_name=target.username,
        before=old_role,
        after=payload.role,
    )
    await session.commit()
    return {"ok": True}


@router.delete("/{kid}/members/{uid}")
async def revoke(kid: int, uid: UUID, user: CurrentUser, session: DbSession):
    role = await manage(session, user, kid)
    m = await session.get(Membership, (kid, uid))
    if not m:
        raise NotFoundError()
    if role != "owner" and m.role in ("owner", "manager"):
        raise PermissionDeniedError()
    member = await session.get(User, uid)
    audit.record(
        session,
        "library.member_remove",
        library_id=kid,
        target_id=uid,
        target_name=member.username if member else None,
        before=m.role,
    )
    await session.delete(m)
    await session.commit()
    return {"ok": True}

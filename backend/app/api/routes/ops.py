"""按库统计，完整问题和核验明细只向系统管理员展示。"""

from uuid import UUID
from fastapi import APIRouter, BackgroundTasks
from sqlalchemy import distinct, func, select, union
from pydantic import BaseModel, Field

from app.api.deps import DbSession, CurrentAdmin, CurrentUser, Manager
from app.core.scope import base_id
from app.core.config import settings
from app.core.exceptions import NotFoundError, ConflictError
from app.db.models import (
    Alias,
    Document,
    DocumentChunk,
    Experiment,
    KnowledgeFact,
    QueryTrace,
)
from app.db.repositories.chunk_repo import _permission_where
from app.services.permission_service import compute_user_permission_tags, is_admin
from app.services import audit, usage
from app.services.knowledge import visible
from app.services.benchmark import signature, run_experiment
from app.evaluation.dataset import load_dataset, list_datasets

router = APIRouter(prefix="/ops", tags=["ops"])


@router.get("/overview")
async def overview(user: CurrentUser, session: DbSession):
    tags = compute_user_permission_tags(user)
    where = _permission_where(tags)
    docs = await session.scalar(
        select(func.count(Document.id)).where(where, Document.status == "ready")
    )
    chunks = await session.scalar(
        select(func.count(DocumentChunk.id))
        .join(Document)
        .where(where, Document.status == "ready")
    )
    facts = (
        visible(tags)
        .with_only_columns(
            KnowledgeFact.subject,
            KnowledgeFact.target,
            KnowledgeFact.relation,
            maintain_column_froms=True,
        )
        .order_by(None)
        .subquery()
    )
    # “摘录”只是词条摘要，不是实体之间的关系
    linked = facts.c.relation != "摘录"
    names = union(
        select(facts.c.subject).where(linked), select(facts.c.target).where(linked)
    ).subquery()
    entities = await session.scalar(select(func.count()).select_from(names))
    edges, wiki = (
        await session.execute(
            select(
                func.count().filter(linked), func.count(distinct(facts.c.subject))
            ).select_from(facts)
        )
    ).one()

    admin = is_admin(user)
    owner = None if admin else user.id
    recent = []
    if admin:
        rows = await session.scalars(
            select(QueryTrace)
            .where(QueryTrace.library_id == base_id.get())
            .order_by(QueryTrace.created_at.desc())
            .limit(40)
        )
        recent = [
            dict(
                **r.payload,
                id=str(r.id),
                at=r.created_at.isoformat(),
                tokens=r.payload["input"] + r.payload["output"],
            )
            for r in rows
        ]
    return dict(
        local=settings.local_mode,
        model="本地摘录" if settings.local_mode else settings.chat_model,
        judge=settings.eval_judge_model or "主模型自评",
        docs=docs,
        chunks=chunks,
        entities=entities,
        edges=edges,
        wiki=wiki,
        modes={
            m["mode"]: m["count"]
            for m in await usage.by_mode(session, days=7, user_id=owner)
        },
        rows=recent,
        **await usage.summary(session, days=7, user_id=owner),
    )


class TestPlan(BaseModel):
    dataset: str
    limit: int = Field(ge=1, le=100)
    judge: bool = False
    paired: bool = False


@router.get("/experiments")
async def experiments(admin: CurrentAdmin, session: DbSession):
    rows = await session.scalars(
        select(Experiment)
        .where(Experiment.library_id == base_id.get())
        .order_by(Experiment.created_at.desc())
        .limit(30)
    )
    return dict(
        datasets=dict(list_datasets()),
        items=[dict(id=e.id, created=e.created_at, **e.details) for e in rows],
    )


@router.post("/experiments")
async def compare(
    plan: TestPlan, admin: CurrentAdmin, session: DbSession, tasks: BackgroundTasks
):
    if plan.dataset not in dict(list_datasets()):
        raise NotFoundError()
    n = min(plan.limit, len(load_dataset(plan.dataset)))
    item = Experiment(
        details=dict(
            **plan.model_dump(),
            snapshot=await signature(session),
            status="running",
            total=n * 4,
            model="offline" if settings.local_mode else settings.chat_model,
            rows=[],
            summary={},
        )
    )
    session.add(item)
    await session.commit()
    tasks.add_task(run_experiment, base_id.get(), item.id)
    return {"id": item.id}


@router.delete("/experiments/{eid}")
async def cancel_or_delete(
    eid: UUID,
    admin: CurrentAdmin,
    session: DbSession,
    force: bool = False,
):
    item = await session.get(Experiment, eid)
    if not item or item.library_id != base_id.get():
        raise NotFoundError()
    if item.details.get("status") == "running" and not force:
        item.details = {**item.details, "status": "cancelled"}
        await session.commit()
        return {"status": "cancelled"}
    await session.delete(item)
    await session.commit()
    return {"status": "deleted"}


class Mapping(BaseModel):
    alias: str = Field(min_length=2, max_length=100)
    canonical: str = Field(min_length=2, max_length=100)


@router.get("/aliases")
async def aliases(admin: Manager, session: DbSession):
    return (
        await session.scalars(select(Alias).where(Alias.library_id == base_id.get()))
    ).all()


@router.put("/aliases")
async def bind(mapping: Mapping, admin: Manager, session: DbSession):
    a, b = mapping.alias.strip(), mapping.canonical.strip()
    existing = await aliases(admin, session)
    if (
        a == b
        or not a
        or not b
        or any(
            i.canonical == a or i.alias == b or i.alias == a and i.canonical != b
            for i in existing
        )
    ):
        raise ConflictError("名称有歧义、重复或会产生循环，请先移除原映射")
    await session.merge(Alias(library_id=base_id.get(), alias=a, canonical=b))
    audit.record(session, "alias.bind", target_name=a, canonical=b)
    await session.commit()
    return {"ok": True}


@router.delete("/aliases")
async def unlink(alias: str, admin: Manager, session: DbSession):
    row = await session.get(Alias, (base_id.get(), alias))
    if not row:
        raise NotFoundError()
    audit.record(session, "alias.unlink", target_name=alias, canonical=row.canonical)
    await session.delete(row)
    await session.commit()
    return {"ok": True}

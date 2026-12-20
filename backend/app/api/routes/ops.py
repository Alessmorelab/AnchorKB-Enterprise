"""按库统计，完整问题和核验明细只向系统管理员展示。"""

from uuid import UUID
from collections import Counter
from datetime import datetime, timedelta, UTC
from fastapi import APIRouter, BackgroundTasks
from sqlalchemy import select, func
from pydantic import BaseModel, Field

from app.api.deps import DbSession, CurrentAdmin, CurrentUser, Manager
from app.core.scope import base_id
from app.core.config import settings
from app.core.exceptions import NotFoundError, ConflictError
from app.db.models import QueryTrace, Experiment, Alias, Document, DocumentChunk
from app.db.repositories.chunk_repo import _permission_where
from app.services.permission_service import compute_user_permission_tags, is_admin
from app.services.knowledge import visible
from app.services.benchmark import aggregate, signature, run_experiment, MODES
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
    from app.db.models import KnowledgeFact

    facts = (
        await session.execute(
            visible(tags).with_only_columns(
                KnowledgeFact.subject,
                KnowledgeFact.target,
                KnowledgeFact.relation,
                maintain_column_froms=True,
            )
        )
    ).all()
    stmt = (
        select(QueryTrace)
        .where(
            QueryTrace.library_id == base_id.get(),
            QueryTrace.created_at >= datetime.now(UTC) - timedelta(days=7),
        )
        .order_by(QueryTrace.created_at.desc())
        .limit(1000)
    )
    if not is_admin(user):
        stmt = stmt.where(QueryTrace.user_id == user.id)
    traces = (await session.scalars(stmt)).all()
    rows = [
        dict(
            **r.payload,
            id=str(r.id),
            at=r.created_at.isoformat(),
            tokens=r.payload["input"] + r.payload["output"],
        )
        for r in traces
    ]
    daily = Counter(r["at"][:10] for r in rows)
    result = aggregate([r for r in rows if r["status"] == "ok"])
    return dict(
        local=settings.local_mode,
        model="本地摘录" if settings.local_mode else settings.chat_model,
        judge=settings.eval_judge_model or "主模型自评",
        docs=docs,
        chunks=chunks,
        entities=len({v for a, b, r in facts if r != "摘录" for v in (a, b)}),
        edges=sum(r != "摘录" for _, _, r in facts),
        wiki=len({a for a, _, _ in facts}),
        stats=result,
        requests=len(rows),
        modes={m: aggregate([r for r in rows if r["mode"] == m]) for m in MODES},
        daily=[
            dict(
                date=(
                    day := (datetime.now(UTC) - timedelta(days=i)).date().isoformat()
                ),
                count=daily[day],
                tokens=sum(r["tokens"] for r in rows if r["at"][:10] == day),
            )
            for i in reversed(range(7))
        ],
        tokens=sum(r["tokens"] for r in rows),
        cache=sum(r["cache"] for r in rows),
        completed=sum(r["status"] == "ok" for r in rows),
        failures=sum(r["status"] != "ok" for r in rows),
        refused=sum(r["refused"] and r["status"] == "ok" for r in rows),
        costs=sum(r["cost"] for r in rows if r.get("cost") is not None)
        if any("cost" in r for r in rows)
        else None,
        rows=rows[:40] if is_admin(user) else [],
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
    await session.commit()
    return {"ok": True}


@router.delete("/aliases")
async def unlink(alias: str, admin: Manager, session: DbSession):
    row = await session.get(Alias, (base_id.get(), alias))
    if not row:
        raise NotFoundError()
    await session.delete(row)
    await session.commit()
    return {"ok": True}

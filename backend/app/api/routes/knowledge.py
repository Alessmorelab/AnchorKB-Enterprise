"""Wiki 主题、图谱和管理员审核。"""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import or_, func
from pydantic import BaseModel, Field

from app.api.deps import DbSession, Manager, CurrentUser, RateLimited
from app.db.models import KnowledgeFact as Fact
from app.services.wiki import wiki_page, WikiPage
from app.services.knowledge import visible, review
from app.services.permission_service import compute_user_permission_tags
from app.services.semantic_cache_service import invalidate_semantic_cache
from app.core.scope import access

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class Decision(BaseModel):
    revision: int = Field(ge=1)
    action: Literal["accept", "reject", "restore"]


class HistoryItem(BaseModel):
    state: str
    actor: str
    at: str


class FactRead(BaseModel):
    id: UUID
    subject: str
    relation: str
    target: str
    summary: str
    method: str
    state: str
    effective: str | None
    revision: int
    history: list[HistoryItem]
    tags: list[str]
    chunk_id: UUID
    document_id: UUID
    name: str
    page: int | None
    version: int


class FactPage(BaseModel):
    items: list[FactRead]
    total: int


@router.get("/facts", operation_id="listFacts", response_model=FactPage)
async def facts(
    session: DbSession,
    user: CurrentUser,
    q: str = Query("", max_length=100),
    topic: str = Query("", max_length=150),
    relation: str = Query("", max_length=48),
    edges_only: bool = False,
    page: int = Query(1, ge=1),
    state: Literal["active", "pending", "archived", "rejected", "all"] = "active",
):
    admin = access.get() in ("owner", "manager")
    stmt = visible(
        compute_user_permission_tags(user), reviewed_only=not admin or state == "active"
    )
    if state != "all":
        stmt = stmt.where(Fact.state == state)
    if q.strip():
        stmt = stmt.where(
            or_(
                *(
                    col.icontains(q.strip(), autoescape=True)
                    for col in (Fact.subject, Fact.relation, Fact.target, Fact.summary)
                )
            )
        )
    if relation:
        stmt = stmt.where(Fact.relation == relation)
    if edges_only:
        stmt = stmt.where(Fact.relation != "摘录")
    if topic:
        stmt = stmt.where(or_(Fact.subject == topic, Fact.target == topic))
    total = await session.scalar(select_count(stmt))
    rows = await session.execute(
        stmt.order_by(Fact.created_at.desc(), Fact.id)
        .limit(100)
        .offset((page - 1) * 100)
    )
    items = []
    for f, c, d in rows:
        items.append(
            dict(
                id=f.id,
                subject=f.subject,
                relation=f.relation,
                target=f.target,
                summary=f.summary,
                method=f.method,
                state=f.state,
                effective=f.effective,
                revision=f.revision,
                history=f.history if admin else [],
                tags=d.permission_tags if admin else [],
                chunk_id=c.id,
                document_id=d.id,
                name=d.name,
                page=c.page_no,
                version=d.version,
            )
        )
    return dict(items=items, total=total)


def select_count(stmt):
    return stmt.with_only_columns(func.count(), maintain_column_froms=True)


@router.post("/facts/{fact_id}/review", operation_id="reviewFact")
async def decide(fact_id: UUID, payload: Decision, session: DbSession, admin: Manager):
    result = await review(
        session,
        fact_id,
        payload.revision,
        payload.action,
        admin.username,
        compute_user_permission_tags(admin),
    )
    await invalidate_semantic_cache()
    return result


@router.get("/wiki", operation_id="getWiki", response_model=WikiPage)
async def get_wiki(
    session: DbSession,
    user: CurrentUser,
    _limit: RateLimited,
    topic: str = Query(min_length=1, max_length=150),
):
    return await wiki_page(session, topic, compute_user_permission_tags(user))


@router.get("/graph", operation_id="graphSummary")
async def graph_summary(user: CurrentUser, session: DbSession):
    """全库只聚合授权边。节点点选后由 facts 分页加载单个邻域。"""
    from sqlalchemy import select, union_all

    from app.services.community import is_value

    edges = (
        visible(compute_user_permission_tags(user))
        .where(Fact.relation != "摘录")
        .with_only_columns(
            Fact.subject, Fact.target, Fact.relation, maintain_column_froms=True
        )
        .cte("edges")
    )
    endpoints = union_all(
        select(edges.c.subject.label("name")), select(edges.c.target.label("name"))
    ).subquery()
    nodes = await session.execute(
        select(endpoints.c.name, func.count())
        .group_by(endpoints.c.name)
        .order_by(func.count().desc(), endpoints.c.name)
    )
    relations = (
        await session.execute(
            select(edges.c.relation, func.count())
            .group_by(edges.c.relation)
            .order_by(func.count().desc(), edges.c.relation)
        )
    ).all()
    return {
        "nodes": [[name, n] for name, n in nodes if not is_value(name)],
        "relations": [[rel, n] for rel, n in relations],
        "total": sum(n for _, n in relations),
    }


@router.get("/communities", operation_id="listCommunities")
async def list_communities(
    user: CurrentUser,
    session: DbSession,
    limit: int = Query(10, ge=1, le=20),
):
    from app.services.community import build_communities

    return {
        "items": await build_communities(
            session, compute_user_permission_tags(user), max_communities=limit
        )
    }


@router.get("/subgraph", operation_id="getSubgraph")
async def get_subgraph(
    user: CurrentUser,
    session: DbSession,
    topic: str = Query("", max_length=150),
    relation: str = Query("", max_length=100),
    max_nodes: int = Query(42, ge=8, le=80),
):
    from app.services.community import build_subgraph

    return await build_subgraph(
        session,
        compute_user_permission_tags(user),
        center=topic,
        relation=relation or None,
        max_nodes=max_nodes,
    )


@router.get("/path", operation_id="findGraphPath")
async def get_graph_path(
    user: CurrentUser,
    session: DbSession,
    source: str = Query(min_length=1, max_length=150),
    target: str = Query(min_length=1, max_length=150),
):
    from app.services.community import find_shortest_path

    return await find_shortest_path(
        session,
        compute_user_permission_tags(user),
        source=source,
        target=target,
    )

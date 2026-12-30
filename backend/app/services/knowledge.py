"""事实的生命周期。所有读取均从切片连接到当前文档，按当前权限过滤。"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.scope import base_id
from app.core.exceptions import ConflictError, NotFoundError
from app.db.models import Document, DocumentChunk, KnowledgeFact as Fact
from app.db.repositories.chunk_repo import _permission_where, _published
from app.db.repositories.ingestion_task_repo import IngestionTaskRepository
from app.db.session import AsyncSessionLocal
from app.ingestion.knowledge import extract
from app.services import audit
from app.services.outdated import STALE, narrow

# 多值关系（例如依赖、包含）允许同时成立。单值属性冲突进入审批。
SINGLE = {
    "负责人",
    "维护团队",
    "管理方",
    "提供方",
    "位于",
    "归口部门",
    "上限",
    "最长",
    "期限",
    "为",
    "是",
    "属于",
    "端口",
    "版本",
    "地址",
    "值",
}


def visible(tags, *, reviewed_only=True):
    stmt = (
        select(Fact, DocumentChunk, Document)
        .select_from(Fact)
        .join(DocumentChunk, Fact.chunk_id == DocumentChunk.id)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(Document.status == "ready")
    )
    condition = _permission_where(tags)
    if condition is not None:
        stmt = stmt.where(condition)
    if reviewed_only:
        stmt = stmt.where(Fact.state == "active", _published())
    return stmt


async def lock(session):
    # 仅在落库/审核的短事务中串行化，同一批的抽取和模型请求在锁外完成。
    await session.execute(text("SELECT pg_advisory_xact_lock(61385409)"))


def event(state, actor):
    return dict(state=state, actor=actor, at=datetime.now(UTC).isoformat())


def change(row, state, actor):
    row.state = state
    row.revision += 1
    row.history = [*row.history, event(state, actor)]


async def group(session, subject, relation, tags, document_id):
    """其他文档中同一可见范围的同名属性。

    同一份文件列出多个值，说明这个属性本来就分情况（如各密级的保密期限），不是新旧冲突。
    待审核的事实会隔离整段原文，误判会让用户查不到内容。
    """
    stmt = (
        select(Fact)
        .join(DocumentChunk, Fact.chunk_id == DocumentChunk.id)
        .join(Document, DocumentChunk.document_id == Document.id)
        .where(
            Document.status == "ready",
            Document.id != document_id,
            Document.library_id == base_id.get(),
            Fact.subject == subject,
            Fact.relation == relation,
            Document.permission_tags.contains(tags),
            Document.permission_tags.contained_by(tags),
        )
    )
    return (await session.scalars(stmt)).all()


async def compile_document(
    document_id: UUID, *, publish=False, increment=False, task_id: UUID | None = None
):
    """只抽取新增切片。失败重试不会重复写入，旧版切片由 FK 自动清除。

    传入 task_id 时，文档发布与任务完成在同一事务提交，任务已被回收则放弃发布。
    """
    async with AsyncSessionLocal() as session:
        doc = await session.get(Document, document_id)
        if not doc:
            return
        base_id.set(doc.library_id)
        name = doc.name
        digest = doc.file_hash
        missing = (
            select(DocumentChunk.id, DocumentChunk.content)
            .where(
                DocumentChunk.document_id == document_id,
                ~select(Fact.id).where(Fact.chunk_id == DocumentChunk.id).exists(),
            )
            .order_by(DocumentChunk.chunk_index)
        )
        rows = (await session.execute(missing)).all()
    batch = await prepare_facts(rows, name)
    async with AsyncSessionLocal() as session, session.begin():
        await lock(session)
        doc = await session.get(Document, document_id, with_for_update=True)
        if not doc or doc.file_hash != digest:
            raise ConflictError("文档已更新，编译结果已丢弃")
        tasks = IngestionTaskRepository(session)
        if task_id and not await tasks.lock_running(task_id):
            raise ConflictError("任务已被回收，编译结果已丢弃")
        remaining = set((await session.execute(missing)).scalars())
        await save_facts(session, doc, batch, remaining)
        if publish:
            doc.status = "ready"
            doc.error_message = None
            if increment:
                doc.version += 1
        if task_id:
            await tasks.mark_success(task_id)
    # 明确早于现有说法的内容会自动归档，同样只隔离那一句
    async with AsyncSessionLocal() as session:
        stale = await session.scalars(
            select(Fact.chunk_id)
            .join(DocumentChunk)
            .where(DocumentChunk.document_id == document_id, Fact.state.in_(STALE))
        )
        await narrow(session, stale.all())


async def prepare_facts(rows, name):
    import asyncio

    sem = asyncio.Semaphore(12)

    async def _one(cid, content):
        async with sem:
            method, claims = await extract(content, name)
        seen = set()
        out = []
        for c in claims:
            key = (c.subject, c.relation, c.target)
            if key in seen:
                continue
            seen.add(key)
            out.append(
                Fact(
                    chunk_id=cid,
                    subject=c.subject,
                    relation=c.relation,
                    target=c.target,
                    summary=c.summary,
                    method=method,
                    effective=c.effective.isoformat() if c.effective else None,
                )
            )
        return out

    groups = await asyncio.gather(*(_one(cid, content) for cid, content in rows))
    return [fact for group_items in groups for fact in group_items]


async def save_facts(session, doc, batch, remaining):
    groups = {}
    for fact in batch:
        if fact.chunk_id not in remaining:
            continue
        state = "active"
        if fact.relation in SINGLE:
            key = (fact.subject, fact.relation)
            if key not in groups:
                groups[key] = await group(session, *key, doc.permission_tags, doc.id)
            active = [
                f
                for f in groups[key]
                if f.state == "active" and f.target != fact.target
            ]
            if active:
                # 只自动淘汰明确早于已发布事实的候选。更新或日期不明时必须审核。
                state = (
                    "archived"
                    if fact.effective
                    and any(
                        f.effective and f.effective > fact.effective for f in active
                    )
                    else "pending"
                )
        fact.state = state
        fact.history = [event(state, fact.method)]
        session.add(fact)


async def review(
    session: AsyncSession,
    fact_id: UUID,
    revision: int,
    action: str,
    actor: str,
    tags: list[str],
):
    await lock(session)
    row = (
        await session.execute(
            visible(tags, reviewed_only=False).where(Fact.id == fact_id)
        )
    ).first()
    if not row:
        raise NotFoundError("来源已失效")
    fact, _, doc = row
    expected = {"accept": "pending", "reject": "pending", "restore": "archived"}
    if fact.revision != revision or fact.state != expected[action]:
        raise ConflictError("条目已变更，请刷新后再审核")
    stale = set()
    if action == "reject":
        change(fact, "rejected", actor)
        stale.add(fact.chunk_id)
    else:
        for other in await group(
            session, fact.subject, fact.relation, doc.permission_tags, doc.id
        ):
            if other.state == "active" and other.target != fact.target:
                change(other, "archived", actor)
                stale.add(other.chunk_id)
            elif other.state in ("pending", "archived"):
                # 其他审核者必须基于新的对比内容重新确认。
                other.revision += 1
        change(fact, "active", actor)
    audit.record(
        session,
        "fact.review",
        target_id=fact.id,
        target_name=f"{fact.subject} {fact.relation} {fact.target}",
        result={"accept": "采用", "reject": "驳回", "restore": "恢复"}[action],
    )
    result = {"state": fact.state, "revision": fact.revision}
    await session.commit()
    await narrow(session, stale)
    return result


async def retag(session, doc, tags):
    """变更可见范围时，重新检查即将进入该范围的已发布单值事实。"""
    await lock(session)
    await session.refresh(doc, with_for_update=True)
    if set(tags) == set(doc.permission_tags):
        return
    current = await session.scalars(
        select(Fact).join(DocumentChunk).where(DocumentChunk.document_id == doc.id)
    )
    for f in current:
        f.revision += 1
        if f.state == "active" and f.relation in SINGLE:
            siblings = await group(session, f.subject, f.relation, tags, doc.id)
            if any(
                other.state == "active" and other.target != f.target
                for other in siblings
            ):
                change(f, "pending", "权限调整")
    doc.permission_tags = tags

"""切片编辑、任务回收、文档搜索与缓存失效的真实数据库测试。

需要一次性的 PostgreSQL（rag-kb-postgres 镜像）和 Redis Stack，未配置时跳过：
    TEST_DATABASE_URL=postgresql+asyncpg://... TEST_REDIS_URL=redis://... pytest
"""

import hashlib
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi import UploadFile
from sqlalchemy import select

from app.core.config import settings
from app.core.exceptions import ConflictError, ValidationError
from app.db.models import Document, DocumentChunk, IngestionTask, KnowledgeFact
from app.db.repositories.chunk_repo import DocumentChunkRepository
from app.ingestion import pipeline, recovery
from app.ingestion.local import LocalEmbeddings
from app.ingestion.splitter import content_hash
from app.services import document_service, knowledge, outdated
from app.services.document_service import DocumentService
from tests.conftest import REDIS_URL, needs_db, needs_redis

async def add_document(sessions, name="制度.md", *, contents=(), **fields):
    async with sessions() as session:
        doc = Document(
            **{
                "name": name,
                "file_hash": uuid4().hex * 2,
                "mime_type": "text/markdown",
                "size": 1,
                "cos_bucket": "local",
                "cos_object_key": "k",
                "cos_region": "local",
                "status": "ready",
                "versions": [],
                "permission_tags": [],
                **fields,
            }
        )
        session.add(doc)
        await session.flush()
        for i, content in enumerate(contents):
            chunk = DocumentChunk(
                document_id=doc.id,
                content=content,
                embedding=LocalEmbeddings().embed_query(content),
                chunk_index=i,
                chunk_hash=content_hash(content),
                extra_metadata={},
            )
            session.add(chunk)
        await session.commit()
    await knowledge.compile_document(doc.id)
    return doc


async def add_task(sessions, doc, *, status="pending", age=0, kind="ingest"):
    then = datetime.now(timezone.utc) - timedelta(seconds=age)
    async with sessions() as session:
        task = IngestionTask(
            document_id=doc.id, task_type=kind, status=status, created_at=then
        )
        if status == "running":
            task.started_at = task.heartbeat_at = then
        session.add(task)
        await session.commit()
        return task


async def fetch(sessions, model, key):
    async with sessions() as session:
        return await session.get(model, key)


async def chunks_of(sessions, doc):
    async with sessions() as session:
        return await DocumentChunkRepository(session).list_all_by_document(doc.id)


async def facts_of(sessions, chunk_id):
    async with sessions() as session:
        rows = await session.scalars(
            select(KnowledgeFact).where(KnowledgeFact.chunk_id == chunk_id)
        )
        return {(f.subject, f.target): f.state for f in rows}


# ---------- 切片编辑 ----------


@needs_db
@pytest.mark.asyncio
async def test_edit_chunk_replaces_text_vector_index_and_facts(db):
    doc = await add_document(db, contents=["星桥系统由云杉团队维护。"])
    [chunk] = await chunks_of(db, doc)
    assert await facts_of(db, chunk.id) == {("星桥系统", "云杉团队"): "active"}

    text = "星桥系统由极光团队维护。"
    async with db() as session:
        updated = await DocumentService(session).update_chunk(
            doc.id, chunk.id, content=f"  {text}\n", section_path="职责"
        )
        assert (updated.content, updated.section_path) == (text, "职责")

    [saved] = await chunks_of(db, doc)
    assert saved.chunk_hash == content_hash(text) and len(saved.chunk_hash) == 32
    assert list(saved.embedding) == pytest.approx(LocalEmbeddings().embed_query(text))
    assert "极光" in saved.content_tsv and "云杉" not in saved.content_tsv
    assert await facts_of(db, chunk.id) == {("星桥系统", "极光团队"): "active"}


@needs_db
@pytest.mark.asyncio
async def test_edit_conflicting_with_other_document_needs_review(db):
    await add_document(db, "a.md", contents=["星桥系统由云杉团队维护。"])
    doc = await add_document(db, "b.md", contents=["占位内容"])
    [chunk] = await chunks_of(db, doc)
    async with db() as session:
        await DocumentService(session).update_chunk(
            doc.id, chunk.id, content="星桥系统由极光团队维护。"
        )
    assert await facts_of(db, chunk.id) == {("星桥系统", "极光团队"): "pending"}


@needs_db
@pytest.mark.asyncio
async def test_values_listed_in_one_document_do_not_hide_it(db):
    """分情况列出的多个值不是新旧冲突。误判会隔离整段原文，让用户查不到。"""
    terms = "保密期限最长为三十年。保密期限最长为二十年。保密期限最长为十年。"
    law = await add_document(db, "a.md", contents=[terms])
    other = await add_document(db, "b.md", contents=["云梯由甲组维护。"])
    async with db() as session:
        for doc in (law, other):
            [chunk] = await chunks_of(db, doc)
            facts = await facts_of(db, chunk.id)
            assert facts and set(facts.values()) == {"active"}
            repo = DocumentChunkRepository(session)
            assert await repo.published_sources({chunk.id}, ["*"])
    [chunk] = await chunks_of(db, law)
    assert {t for _, t in await facts_of(db, chunk.id)} == {"三十年", "二十年", "十年"}

    # 与其他文件不一致时仍须审核，采用后只替换其他文件的旧值
    newer = await add_document(db, "c.md", contents=["云梯由乙组维护。云梯由丙组维护。"])
    [chunk] = await chunks_of(db, newer)
    assert set((await facts_of(db, chunk.id)).values()) == {"pending"}
    for target in ("乙组", "丙组"):
        async with db() as session:
            fact = await session.scalar(
                select(KnowledgeFact).where(
                    KnowledgeFact.chunk_id == chunk.id, KnowledgeFact.target == target
                )
            )
            await knowledge.review(
                session, fact.id, fact.revision, "accept", "admin", ["*"]
            )
    assert set((await facts_of(db, chunk.id)).values()) == {"active"}
    [old] = await chunks_of(db, other)
    assert await facts_of(db, old.id) == {("云梯", "甲组"): "archived"}


TEAMS = """## 维护团队
潮汐网关由云杉团队维护。订单中心由青松团队维护。机房在三楼。"""


async def decide(sessions, doc, target, action):
    async with sessions() as session:
        fact = await session.scalar(
            select(KnowledgeFact)
            .join(DocumentChunk)
            .where(DocumentChunk.document_id == doc.id, KnowledgeFact.target == target)
        )
        return await knowledge.review(
            session, fact.id, fact.revision, action, "admin", ["*"]
        )


async def readable(sessions, doc):
    """问答能用到的原文。"""
    async with sessions() as session:
        ids = {c.id for c in await chunks_of(sessions, doc)}
        found = await DocumentChunkRepository(session).published_sources(ids, ["*"])
        return sorted(content for content, _, _ in found.values())


@needs_db
@pytest.mark.asyncio
async def test_accepting_a_change_only_hides_the_replaced_sentence(db):
    old = await add_document(db, "a.md", contents=[TEAMS])
    new = await add_document(db, "b.md", contents=["潮汐网关由鲲鹏团队维护。"])
    result = await decide(db, new, "鲲鹏团队", "accept")
    assert result == {"state": "active", "revision": 2}

    rest = "## 维护团队\n订单中心由青松团队维护。机房在三楼。"
    assert await readable(db, old) == [rest]
    kept, held = await chunks_of(db, old)
    assert (kept.content, held.content) == (
        rest,
        "## 维护团队\n潮汐网关由云杉团队维护。",
    )
    assert kept.chunk_hash == content_hash(rest) != held.chunk_hash
    assert await facts_of(db, kept.id) == {("订单中心", "青松团队"): "active"}
    assert await facts_of(db, held.id) == {("潮汐网关", "云杉团队"): "archived"}
    async with db() as session:
        repo = DocumentChunkRepository(session)
        # 保留的内容按新正文重新生成了向量
        query = LocalEmbeddings().embed_query(rest)
        [(hit, distance), *_] = await repo.vector_search(query, 3)
        assert hit.id == kept.id and distance == pytest.approx(0, abs=1e-6)

    # 恢复旧说法后，两段都能查到，这次轮到新说法被隔离
    await decide(db, old, "云杉团队", "restore")
    assert await readable(db, old) == sorted([rest, held.content])
    assert await readable(db, new) == []


@needs_db
@pytest.mark.asyncio
async def test_rejecting_a_change_keeps_the_rest_of_the_new_document(db):
    await add_document(db, "a.md", contents=["潮汐网关由云杉团队维护。"])
    text = "潮汐网关由鲲鹏团队维护。值班电话改为 8100。"
    new = await add_document(db, "b.md", contents=[text])
    assert await readable(db, new) == []
    await decide(db, new, "鲲鹏团队", "reject")
    assert await readable(db, new) == ["值班电话改为 8100。"]


@needs_db
@pytest.mark.asyncio
async def test_whole_passage_stays_hidden_when_it_cannot_be_split(db, monkeypatch):
    old = await add_document(db, "a.md", contents=[TEAMS])
    new = await add_document(db, "b.md", contents=["潮汐网关由鲲鹏团队维护。"])

    class Down:
        async def aembed_documents(self, _):
            raise RuntimeError("向量服务不可用")

    monkeypatch.setattr(outdated.embedder, "get_embeddings", Down)
    # 审核照常生效，只是没有缩小隔离范围
    assert (await decide(db, new, "鲲鹏团队", "accept"))["state"] == "active"
    assert await readable(db, old) == []
    [chunk] = await chunks_of(db, old)
    assert chunk.content == TEAMS


@needs_db
@pytest.mark.asyncio
async def test_edit_rejected_when_empty_pending_or_changed(db, monkeypatch):
    doc = await add_document(db, contents=["原文"])
    [chunk] = await chunks_of(db, doc)
    async with db() as session:
        with pytest.raises(ValidationError):
            await DocumentService(session).update_chunk(doc.id, chunk.id, content=" \n")

    # 模型调用期间他人已经保存，后提交者不能覆盖
    original = knowledge.prepare_facts

    async def racing(rows, name):
        async with db() as other:
            row = await other.get(DocumentChunk, chunk.id)
            row.content, row.chunk_hash = "他人版本", content_hash("他人版本")
            await other.commit()
        return await original(rows, name)

    monkeypatch.setattr(knowledge, "prepare_facts", racing)
    async with db() as session:
        with pytest.raises(ConflictError):
            await DocumentService(session).update_chunk(
                doc.id, chunk.id, content="我的版本"
            )
    assert [c.content for c in await chunks_of(db, doc)] == ["他人版本"]

    async with db() as session:
        (await session.get(Document, doc.id)).pending = {"task": "x"}
        await session.commit()
    async with db() as session:
        with pytest.raises(ConflictError):
            await DocumentService(session).update_chunk(
                doc.id, chunk.id, content="新内容"
            )


@needs_db
@pytest.mark.asyncio
async def test_delete_chunk_and_cached_quote_check(db):
    doc = await add_document(db, contents=["第一段内容", "第二段内容"])
    first, second = await chunks_of(db, doc)
    quotes = {first.id: first.content}
    async with db() as session:
        repo = DocumentChunkRepository(session)
        assert await repo.quotes_current(quotes, ["*"])
        assert not await repo.quotes_current({first.id: "旧原文"}, ["*"])
    async with db() as session:
        await DocumentService(session).delete_chunk(doc.id, first.id)
    assert [c.id for c in await chunks_of(db, doc)] == [second.id]
    assert await facts_of(db, first.id) == {}
    async with db() as session:
        assert not await DocumentChunkRepository(session).quotes_current(quotes, ["*"])


@needs_db
@pytest.mark.asyncio
async def test_chunk_list_returns_full_text_only_on_request(db):
    from types import SimpleNamespace

    from app.api.routes.documents import list_document_chunks
    from app.core.exceptions import NotFoundError

    text = "第一条 " + "规定内容。" * 40
    doc = await add_document(db, contents=[text], permission_tags=["hr"])

    def member(*tags):
        role = SimpleNamespace(name="staff", permission_tags=list(tags))
        return SimpleNamespace(roles=[role])

    async def read(user, full):
        async with db() as session:
            return await list_document_chunks(doc.id, user, session, 1, 20, full)

    [brief] = (await read(member("hr"), False)).items
    assert brief.content is None and len(brief.content_excerpt) < len(text)
    [whole] = (await read(member("hr"), True)).items
    assert whole.content == text
    # 没有标签的人不能借全文参数绕过权限
    with pytest.raises(NotFoundError):
        await read(member("sales"), True)


# ---------- 任务回收 ----------


@needs_db
@pytest.mark.asyncio
async def test_recover_dead_ingest_only(db):
    dead = await add_document(db, "dead.md", status="parsing")
    lost = await add_document(db, "lost.md", status="uploading")
    live = await add_document(db, "live.md", status="indexing")
    queued = await add_document(db, "queued.md", status="uploading")
    dead_task = await add_task(
        db, dead, status="running", age=settings.ingestion_stale_seconds + 5
    )
    await add_task(db, lost, age=settings.ingestion_queue_timeout_seconds + 5)
    await add_task(db, live, status="running", age=30)
    await add_task(db, queued, age=settings.ingestion_stale_seconds + 5)

    await recovery.recover_stale_tasks()

    assert (await fetch(db, IngestionTask, dead_task.id)).status == "failed"
    for doc, expected in (
        (dead, "failed"),
        (lost, "failed"),
        (live, "indexing"),
        (queued, "uploading"),
    ):
        assert (await fetch(db, Document, doc.id)).status == expected


@needs_db
@pytest.mark.asyncio
async def test_recover_dead_reindex_keeps_current_version(db):
    doc = await add_document(db, contents=["线上内容"])
    task = await add_task(db, doc, status="running", age=9999, kind="reindex")
    async with db() as session:
        (await session.get(Document, doc.id)).pending = {"task": str(task.id)}
        await session.commit()
    await recovery.recover_stale_tasks()
    saved = await fetch(db, Document, doc.id)
    assert (saved.status, saved.pending, saved.version) == ("ready", None, 1)


class Storage:
    async def download(self, key):
        return "星桥系统依赖潮汐网关。".encode()


@needs_db
@pytest.mark.asyncio
async def test_ingest_success_and_duplicate_delivery(db, monkeypatch):
    monkeypatch.setattr(pipeline, "get_file_service", Storage)
    doc = await add_document(db, status="uploading")
    task = await add_task(db, doc)
    await pipeline._run_ingest(doc.id, task.id)
    await pipeline._run_ingest(doc.id, task.id)
    saved = await fetch(db, IngestionTask, task.id)
    assert saved.status == "success" and saved.heartbeat_at
    assert (await fetch(db, Document, doc.id)).status == "ready"
    assert len(await chunks_of(db, doc)) == 1


@needs_db
@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["parse", "facts"])
async def test_recovered_worker_cannot_publish(db, monkeypatch, stage):
    """慢任务被误判回收后，即使随后跑完也不能写入切片或发布文档。"""
    monkeypatch.setattr(pipeline, "get_file_service", Storage)
    doc = await add_document(db, status="uploading")
    task = await add_task(db, doc)

    async def expire():
        async with db() as session:
            row = await session.get(IngestionTask, task.id)
            row.heartbeat_at = datetime.now(timezone.utc) - timedelta(days=1)
            await session.commit()
        await recovery.recover_stale_tasks()

    module, name = (
        (pipeline.parser, "parse") if stage == "parse" else (knowledge, "prepare_facts")
    )
    original = getattr(module, name)

    async def slow(*args):
        await expire()
        return await original(*args)

    monkeypatch.setattr(module, name, slow)
    await pipeline._run_ingest(doc.id, task.id)

    saved = await fetch(db, Document, doc.id)
    assert (saved.status, saved.error_message) == ("failed", recovery.STALE_MESSAGE)
    assert (await fetch(db, IngestionTask, task.id)).status == "failed"
    if stage == "parse":
        assert await chunks_of(db, doc) == []


@needs_db
@pytest.mark.asyncio
async def test_enqueue_failure_is_retryable(db, monkeypatch):
    def broken(*args):
        raise ConnectionError("broker down")

    monkeypatch.setattr(document_service.ingest_document_task, "delay", broken)
    doc = await add_document(db, status="failed")
    async with db() as session:
        with pytest.raises(ValidationError):
            await DocumentService(session, Storage()).retry(doc.id)
    assert (await fetch(db, Document, doc.id)).status == "failed"


# ---------- 文档搜索 ----------


@needs_db
@pytest.mark.asyncio
async def test_search_covers_all_pages_and_respects_permissions(db):
    await add_document(db, "目标制度_100%.md")
    await add_document(db, "目标财报.pdf", mime_type="application/pdf")
    await add_document(db, "目标机密.md", permission_tags=["hr"])
    for i in range(5):
        await add_document(db, f"其他{i}.md", status="failed" if i == 0 else "ready")

    async with db() as session:
        service = DocumentService(session)

        async def names(tags=None, **filters):
            items, total = await service.list_documents(
                1, 2, permission_tags=tags, **filters
            )
            assert len(items) == min(total, 2)
            return {d.name for d in items}, total

        # 目标是最早上传的文档，不在第一页，仍须搜到
        assert (await names(name_query="目标"))[1] == 3
        assert (await names(["ops"], name_query="目标"))[1] == 2
        assert await names(name_query="目标", file_format="pdf") == (
            {"目标财报.pdf"},
            1,
        )
        # 通配符按字面匹配
        assert await names(name_query="100%") == ({"目标制度_100%.md"}, 1)
        assert (await names(name_query="_"))[1] == 1
        assert await service.count_by_status() == {"ready": 7, "failed": 1}
        assert await service.count_by_status(permission_tags=["ops"]) == {
            "ready": 6,
            "failed": 1,
        }


# ---------- 语义缓存 ----------


@needs_redis
@pytest.mark.asyncio
async def test_semantic_cache_invalidation(monkeypatch):
    from app.services import semantic_cache_service as cache

    monkeypatch.setattr(settings, "redis_url", REDIS_URL)
    monkeypatch.setattr(settings, "semantic_cache_enabled", True)
    monkeypatch.setattr(cache, "_CACHE_NAME", f"test_{uuid4().hex}")
    cache.get_semantic_cache.cache_clear()
    try:
        service = cache.get_semantic_cache()
        vector = LocalEmbeddings().embed_query("年假几天")
        entry = dict(
            question="年假几天",
            query_embedding=vector,
            answer="五天",
            citations=[],
            permission_scope=["hr"],
        )
        await service.save(**entry)
        assert (await service.lookup(vector, ["hr"])).answer == "五天"
        await cache.invalidate_semantic_cache()
        assert await service.lookup(vector, ["hr"]) is None
        # 清空后索引仍可继续写入
        await service.save(**entry)
        assert await service.lookup(vector, ["hr"]) is not None
        await service._cache.adelete()
    finally:
        cache.get_semantic_cache.cache_clear()


@needs_db
@pytest.mark.asyncio
async def test_duplicate_upload_does_not_reveal_a_hidden_document(db):
    content = "薪酬调整方案".encode()
    hidden = await add_document(
        db, file_hash=hashlib.sha256(content).hexdigest(), permission_tags=["hr"]
    )

    async def upload(viewer_tags):
        async with db() as session:
            return await DocumentService(session).upload(
                UploadFile(BytesIO(content), filename="a.txt"), viewer_tags=viewer_tags
            )

    with pytest.raises(ConflictError):
        await upload(["public"])
    assert (await upload(["public", "hr"])).id == hidden.id
    assert (await upload(None)).id == hidden.id

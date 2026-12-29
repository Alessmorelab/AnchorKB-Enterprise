"""流式核验与对话历史只接受当前仍可见的引用快照。"""

from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.core.scope import base_id
from app.db.models import (
    AnswerCitation,
    Document,
    DocumentChunk,
    KnowledgeFact,
    Message,
)
from app.db.repositories.chunk_repo import DocumentChunkRepository
from app.db.repositories.conversation_repo import ConversationRepository
from app.services import knowledge
from app.services.document_service import DocumentService
from tests.conftest import needs_db
from tests.test_documents_db import add_document, chunks_of

pytestmark = [needs_db, pytest.mark.asyncio]
HIDDEN = "原文已变更或不可访问，请重新提问。"


async def add_answer(repo, conversation, content, *sources, projected=False):
    answer = repo.make_assistant_message(
        conversation.id, content, extra_metadata={"trace_id": "private"}
    )
    answer.citations = [
        AnswerCitation(
            ordinal=i,
            document_id=chunk.document_id,
            chunk_id=chunk.id,
            document_name="原文件名",
            page_no=1,
            quote=quote,
            retrieval_meta={"sources": ["approved_row"]} if projected else None,
        )
        for i, (chunk, quote) in enumerate(sources, 1)
    ]
    await repo.add_messages([answer])
    return answer.id


async def test_same_id_edit_invalidates_only_outdated_answers(db):
    doc = await add_document(db, contents=["借用七天。", "请先登记。"])
    first, second = await chunks_of(db, doc)
    async with db() as session:
        repo = ConversationRepository(session)
        chat = await repo.create()
        old = await add_answer(
            repo, chat, "旧回答", (second, second.content), (first, first.content)
        )
        await session.commit()

    async with db() as session:
        changed = await DocumentService(session).update_chunk(
            doc.id, first.id, content="借用三天。"
        )
        assert changed.id == first.id
        changed.page_no = 4
        new = await add_answer(
            ConversationRepository(session), chat, "新回答", (changed, changed.content)
        )
        await session.commit()

    async with db() as session:
        chunks = DocumentChunkRepository(session)
        assert await chunks.all_visible({first.id, second.id}, [])
        assert await chunks.all_visible({first.id: changed.content}, [])
        assert not await chunks.all_visible(
            {first.id: first.content, second.id: second.content}, ["*"]
        )
        repo = ConversationRepository(session)
        for rows in (
            await repo.list_messages(chat.id, []),
            await repo.recent_messages(chat.id, 2, []),
        ):
            by_id = {m.id: m for m in rows}
            assert by_id[old].content == HIDDEN
            assert not by_id[old].citations and not by_id[old].extra_metadata
            assert by_id[new].content == "新回答"
            [citation] = by_id[new].citations
            assert (citation.page_no, citation.document_name) == (4, doc.name)
        await session.commit()

    # 只修正读取视图，数据库中仍保存最初的快照。
    async with db() as session:
        assert (await session.get(Message, old)).content == "旧回答"
        stored = await session.scalar(
            select(AnswerCitation).where(AnswerCitation.message_id == new)
        )
        assert (stored.page_no, stored.document_name) == (1, "原文件名")


async def test_unavailable_sources_stay_hidden(db):
    doc = await add_document(db, contents=["受限内容"], permission_tags=["财务"])
    [chunk] = await chunks_of(db, doc)
    quotes = {chunk.id: chunk.content}
    async with db() as session:
        repo = ConversationRepository(session)
        chat = await repo.create()
        await add_answer(repo, chat, "受限回答", (chunk, chunk.content))
        await session.commit()

    async def check_hidden(tags):
        async with db() as session:
            chunks = DocumentChunkRepository(session)
            assert not await chunks.all_visible(quotes, tags)
            [answer] = await ConversationRepository(session).list_messages(
                chat.id, tags
            )
            assert answer.content == HIDDEN and not answer.citations

    await check_hidden([])
    async with db() as session:
        chunks = DocumentChunkRepository(session)
        assert await chunks.all_visible(quotes, ["财务"])
        assert not await chunks.all_visible({uuid4(): chunk.content}, ["*"])
        assert not await chunks.all_visible({chunk.id: ""}, ["*"])
        other = base_id.set(1)
        try:
            await check_hidden(["*"])
        finally:
            base_id.reset(other)
        (await session.get(Document, doc.id)).status = "indexing"
        await session.commit()
    await check_hidden(["*"])
    async with db() as session:
        (await session.get(Document, doc.id)).status = "ready"
        await session.execute(delete(DocumentChunk).where(DocumentChunk.id == chunk.id))
        await session.commit()
    await check_hidden(["*"])


async def test_separate_projections_of_same_table_are_checked_independently(db):
    first = "| 温度 | 25°C |"
    second = "| 湿度 | 65% |"
    pending = "| 海拔 | 1000m |"
    table = "\n".join((first, second, pending))
    doc = await add_document(db, contents=[table], permission_tags=["研发"])
    [chunk] = await chunks_of(db, doc)
    async with db() as session:
        await session.execute(
            delete(KnowledgeFact).where(KnowledgeFact.chunk_id == chunk.id)
        )
        for subject, target, state in (
            ("温度", "25°C", "active"),
            ("湿度", "65%", "active"),
            ("海拔", "1000m", "pending"),
        ):
            session.add(
                KnowledgeFact(
                    chunk_id=chunk.id,
                    subject=subject,
                    relation="参数",
                    target=target,
                    summary=subject,
                    method="rule",
                    state=state,
                )
            )
        repo = ConversationRepository(session)
        chat = await repo.create()
        for quote in (first, second, pending):
            await add_answer(repo, chat, quote, (chunk, quote), projected=True)
        await add_answer(repo, chat, "普通全文引用", (chunk, table))
        await add_answer(repo, chat, "普通引用只有一行", (chunk, first))
        await session.commit()

    async with db() as session:
        chunks = DocumentChunkRepository(session)
        tags = ["研发"]
        assert await chunks.all_visible({chunk.id: first + "\n" + second}, tags)
        assert not await chunks.all_visible({chunk.id: first}, [])
        assert not await chunks.all_visible({chunk.id: table}, tags)
        assert not await chunks.all_visible({chunk.id}, tags)
        assert not await chunks.quotes_current({chunk.id: first}, tags)
        rows = await ConversationRepository(session).list_messages(chat.id, tags)
        assert sorted(m.content for m in rows) == sorted(
            [first, second, HIDDEN, HIDDEN, HIDDEN]
        )

        # 审核最后一行后，原有摘录应继续可读，普通引用不能按子集匹配。
        fact = await session.scalar(
            select(KnowledgeFact).where(
                KnowledgeFact.chunk_id == chunk.id, KnowledgeFact.state == "pending"
            )
        )
        await knowledge.review(
            session, fact.id, fact.revision, "accept", "审核员", tags
        )

    async with db() as session:
        repo = ConversationRepository(session)
        for rows in (
            await repo.list_messages(chat.id, tags),
            await repo.recent_messages(chat.id, 5, tags),
        ):
            assert sorted(m.content for m in rows) == sorted(
                [first, second, pending, "普通全文引用", HIDDEN]
            )
        assert all(m.content == HIDDEN for m in await repo.list_messages(chat.id, []))
        assert not await DocumentChunkRepository(session).quotes_current(
            {chunk.id: first}, tags
        )

        # 原文改动后，仅保留仍有逐字依据的行。事实存在但原行已改写也必须隐藏。
        current = await session.get(DocumentChunk, chunk.id)
        current.content = table.replace(first, "| 温度 | **25°C** |")
        await session.commit()

    async with db() as session:
        rows = await ConversationRepository(session).list_messages(chat.id, tags)
        assert sorted(m.content for m in rows) == sorted(
            [second, pending, HIDDEN, HIDDEN, HIDDEN]
        )

"""目录及能力示例按当前文档权限复核，历史和续聊共享相同的过滤结果。"""

from uuid import uuid4

import pytest
from sqlalchemy import event

from app.core.scope import base_id
from app.db.models import Document, Message
from app.db.repositories.conversation_repo import ConversationRepository
from tests.conftest import needs_db

pytestmark = [needs_db, pytest.mark.asyncio]
HIDDEN = "原文已变更或不可访问，请重新提问。"


def document(name, tags):
    return Document(
        name=name,
        permission_tags=tags,
        status="ready",
        file_hash=uuid4().hex * 2,
        mime_type="text/markdown",
        size=1,
        cos_bucket="local",
        cos_object_key="k",
        cos_region="local",
    )


async def test_intent_history_rechecks_only_documents_used_by_each_reply(db):
    async with db() as session:
        public = document("员工手册.md", [])
        restricted = document("预算明细.md", ["财务"])
        session.add_all([public, restricted])
        repo = ConversationRepository(session)
        chat = await repo.create()

        def reply(intent, *docs):
            return repo.make_assistant_message(
                chat.id,
                "、".join(doc.name for doc in docs) or "你好",
                extra_metadata=dict(
                    intent=intent,
                    visible_documents=[[str(doc.id), doc.name] for doc in docs],
                ),
            )

        catalog = reply("catalog", public, restricted)
        capability = reply("capability", restricted)
        other = reply("capability", public)
        empty = reply("catalog")
        legacy = repo.make_assistant_message(chat.id, "早期普通回答")
        await repo.add_messages([catalog, capability, other, empty, legacy])
        await session.commit()

    async with db() as session:
        repo = ConversationRepository(session)
        # 同一批的多个回复只发出一条文档查询。
        selects = []

        @event.listens_for(session.sync_session, "do_orm_execute")
        def count_docs(state):
            if (
                state.is_select
                and state.statement.column_descriptions[0]["entity"] is Document
            ):
                selects.append(state.statement)

        allowed = await repo.list_messages(chat.id, ["财务"])
        assert len(selects) == 1
        assert {m.id: m.content for m in allowed} == {
            m.id: m.content for m in [catalog, capability, other, empty, legacy]
        }
        for rows in (
            await repo.list_messages(chat.id, []),
            await repo.recent_messages(chat.id, 5, []),
        ):
            by_id = {m.id: m for m in rows}
            for msg in (catalog, capability):
                assert by_id[msg.id].content == HIDDEN
                assert not by_id[msg.id].extra_metadata and not by_id[msg.id].citations
            for msg in (other, empty, legacy):
                assert by_id[msg.id].content == msg.content
        await session.commit()

    async with db() as session:
        saved = await session.get(Message, catalog.id)
        assert saved.content == catalog.content
        assert saved.extra_metadata == catalog.extra_metadata


@pytest.mark.parametrize(
    "change", ["rename", "delete", "indexing", "library", "invalid"]
)
async def test_catalog_requires_matching_ready_document_in_current_library(db, change):
    async with db() as session:
        doc = document("原文件名.md", [])
        session.add(doc)
        repo = ConversationRepository(session)
        chat = await repo.create()
        doc_id = str(doc.id) if change != "invalid" else "invalid"
        msg = repo.make_assistant_message(
            chat.id,
            doc.name,
            extra_metadata={
                "intent": "catalog",
                "visible_documents": [[doc_id, doc.name]],
            },
        )
        await repo.add_messages([msg])
        if change == "rename":
            doc.name = "新版.md"
        elif change == "delete":
            await session.delete(doc)
        elif change == "indexing":
            doc.status = "indexing"
        await session.commit()

    async with db() as session:
        token = base_id.set(1 if change == "library" else base_id.get())
        try:
            [answer] = await ConversationRepository(session).list_messages(
                chat.id, ["*"]
            )
            assert answer.content == HIDDEN and not answer.extra_metadata
        finally:
            base_id.reset(token)

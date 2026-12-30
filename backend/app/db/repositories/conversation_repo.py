"""会话与消息访问层。

约定同其它 repo：不负责 commit，事务边界由 service 控制。
list_page / get / delete 都支持按 user_id 过滤。
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, selectinload

from app.core.scope import base_id
from app.db.models import Conversation, Document, Message, MessageRole
from app.db.repositories.chunk_repo import DocumentChunkRepository, _permission_where

DEFAULT_CONVERSATION_TITLE = "新对话"


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        title: str = DEFAULT_CONVERSATION_TITLE,
        *,
        user_id: UUID | None = None,
    ) -> Conversation:
        conversation = Conversation(title=title, user_id=user_id)
        self.session.add(conversation)
        await self.session.flush()
        return conversation

    async def get(
        self,
        conversation_id: UUID,
        *,
        user_id: UUID | None = None,
    ) -> Conversation | None:
        """按 id 查会话；user_id 非 None 时强制要求归属（admin 路径不传 user_id 即可不限）。"""
        if user_id is None:
            return await self.session.get(Conversation, conversation_id)
        stmt = select(Conversation).where(
            Conversation.library_id == base_id.get(),
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def _hidden_intent_messages(
        self, rows: Sequence[Message], tags: list[str]
    ) -> set[UUID]:
        """目录和能力示例没有切片引用，整批核对当时展示的文档 ID 和名称。"""
        snapshots: dict[UUID, set[tuple[UUID, str]]] = {}
        hidden = set()
        for message in rows:
            meta = message.extra_metadata
            if message.role != MessageRole.ASSISTANT or meta.get("intent") not in (
                "catalog",
                "capability",
            ):
                continue
            entries = meta.get("visible_documents")
            if not isinstance(entries, list):
                hidden.add(message.id)
                continue
            try:
                docs = set()
                for entry in entries:
                    match entry:
                        case [str(doc_id), str(name)]:
                            docs.add((UUID(doc_id), name))
                        case _:
                            raise ValueError("无效的文档快照")
                snapshots[message.id] = docs
            except ValueError:
                hidden.add(message.id)

        ids = {doc_id for docs in snapshots.values() for doc_id, _ in docs}
        if ids:
            stmt = select(Document.id, Document.name).where(
                Document.id.in_(ids),
                Document.status == "ready",
                _permission_where(tags),
            )
            visible = {
                (doc_id, name) for doc_id, name in await self.session.execute(stmt)
            }
            hidden.update(mid for mid, docs in snapshots.items() if not docs <= visible)
        return hidden

    async def _current_history(self, rows, tags):
        # 只改变本次读取的视图，不改动数据库快照。任一跳失效时隐藏整条回答。
        def key(c):
            meta = c.retrieval_meta
            sources = meta.get("sources") if isinstance(meta, dict) else None
            projected = isinstance(sources, list) and "approved_row" in sources
            return c.chunk_id, c.quote, projected

        quotes = {key(c) for m in rows for c in m.citations if c.chunk_id and c.quote}
        ids = {cid for cid, _, projected in quotes if not projected}
        published = await DocumentChunkRepository(self.session).published_sources(
            ids, tags
        )
        current = {
            (cid, content, False): (page, name)
            for cid, (content, page, name) in published.items()
        }
        # 只复核明确标记的行摘录。普通全文引用即使与某条摘录相同，也不能按行放行。
        projections = {(cid, text) for cid, text, projected in quotes if projected}
        if projections:
            from app.retrieval.evidence import table_rows

            tables = await table_rows(
                self.session,
                tags,
                ids={cid for cid, _ in projections},
                include_published=True,
            )
            approved = {cid: set(lines) for cid, (_, _, lines) in tables.items()}
            for cid, quote in projections:
                if cid in approved and approved[cid].issuperset(quote.splitlines()):
                    chunk, name, _ = tables[cid]
                    current[cid, quote, True] = (chunk.page_no, name)

        hidden = await self._hidden_intent_messages(rows, tags)
        for i, message in enumerate(rows):
            if message.id in hidden or any(
                key(c) not in current for c in message.citations
            ):
                rows[i] = Message(
                    id=message.id,
                    conversation_id=message.conversation_id,
                    role=message.role,
                    created_at=message.created_at,
                    content="原文已变更或不可访问，请重新提问。",
                    citations=[],
                    extra_metadata={},
                )
            else:
                for c in message.citations:
                    location = current[key(c)]
                    if (c.page_no, c.document_name) != location:
                        self.session.expunge(c)
                        c.page_no, c.document_name = location
        return rows

    async def list_messages(
        self, conversation_id: UUID, tags: list[str]
    ) -> list[Message]:
        """按时间正序返回所有消息（含引用）。前端展示历史用。"""
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc(), Message.id.asc())
            .options(selectinload(Message.citations))
        )
        return await self._current_history(
            list((await self.session.execute(stmt)).scalars().all()), tags
        )

    async def recent_messages(
        self, conversation_id: UUID, limit: int, tags: list[str]
    ) -> list[Message]:
        """取最近 N 条消息，按时间正序返回。

        N 是消息条数；2N 大致对应 N 轮 user-assistant 对话。
        """
        if limit <= 0:
            return []
        # 先按倒序取 N 条，再在 Python 侧反转为正序
        stmt = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .options(selectinload(Message.citations))
            .limit(limit)
        )
        rows = list((await self.session.execute(stmt)).scalars().all())
        return await self._current_history(list(reversed(rows)), tags)

    async def count_messages(self, conversation_id: UUID) -> int:
        stmt = select(func.count(Message.id)).where(
            Message.conversation_id == conversation_id
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def list_page(
        self,
        page: int,
        page_size: int,
        *,
        user_id: UUID | None = None,
        query: str | None = None,
    ) -> tuple[list[tuple[Conversation, int]], int]:
        """按 updated_at 倒序分页，返回 (会话, 消息数) 列表 + 总数。

        user_id 非 None 时只返回该用户的会话；admin 视角不传即可拿到所有。
        消息数用一次 LEFT JOIN + GROUP BY 拿，避免 N+1 查询。
        """
        page = max(page, 1)
        page_size = max(min(page_size, 100), 1)
        offset = (page - 1) * page_size

        msg_count = func.count(Message.id).label("message_count")
        stmt = (
            select(Conversation, msg_count)
            .outerjoin(Message, Message.conversation_id == Conversation.id)
            .group_by(Conversation.id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(page_size)
            .offset(offset)
        )
        stmt = stmt.where(Conversation.library_id == base_id.get())
        count_stmt = select(func.count(Conversation.id)).where(
            Conversation.library_id == base_id.get()
        )
        if user_id is not None:
            stmt = stmt.where(Conversation.user_id == user_id)
            count_stmt = count_stmt.where(Conversation.user_id == user_id)
        if query and (text := query.strip()):
            # 只搜标题和自己的提问。回答可能含有权限已收回的内容，不能通过搜索探测
            question = aliased(Message)
            asked = (
                select(question.id)
                .where(
                    question.conversation_id == Conversation.id,
                    question.role == MessageRole.USER,
                    question.content.icontains(text, autoescape=True),
                )
                .correlate(Conversation)
                .exists()
            )
            match = or_(Conversation.title.icontains(text, autoescape=True), asked)
            stmt, count_stmt = stmt.where(match), count_stmt.where(match)

        rows = (await self.session.execute(stmt)).all()
        items = [(row[0], int(row[1])) for row in rows]
        total = int((await self.session.execute(count_stmt)).scalar_one())
        return items, total

    async def delete(
        self,
        conversation_id: UUID,
        *,
        user_id: UUID | None = None,
    ) -> bool:
        """硬删会话；messages / answer_citations 由 ON DELETE CASCADE 自动清理。

        返回是否真正删了一行，不存在时返回 False，便于路由 404 兜底。
        """
        # 先 get 一次再 delete：rowcount 在 asyncpg 下没有类型签名，先确认存在再删更直观
        conversation = await self.get(conversation_id, user_id=user_id)
        if conversation is None:
            return False
        await self.session.delete(conversation)
        await self.session.flush()
        return True

    async def update_title_if_default(self, conversation_id: UUID, title: str) -> None:
        """首次提问后把"新对话"自动改成问题前 N 字。

        只在当前 title 仍是默认值时改，避免覆盖用户手动改过的标题。
        """
        new_title = title.strip()
        if not new_title:
            return
        conversation = await self.session.get(Conversation, conversation_id)
        if conversation is None or conversation.title != DEFAULT_CONVERSATION_TITLE:
            return
        conversation.title = new_title[:30]
        await self.session.flush()

    async def add_messages(self, messages: Sequence[Message]) -> None:
        if not messages:
            return
        self.session.add_all(messages)
        await self.session.flush()

    @staticmethod
    def make_user_message(conversation_id: UUID, content: str) -> Message:
        return Message(
            conversation_id=conversation_id, role=MessageRole.USER, content=content
        )

    @staticmethod
    def make_assistant_message(
        conversation_id: UUID,
        content: str,
        *,
        extra_metadata: dict | None = None,
    ) -> Message:
        return Message(
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT,
            content=content,
            extra_metadata=extra_metadata or {},
        )

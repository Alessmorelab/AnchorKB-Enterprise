"""回答反馈：提问者评价，管理员据此发现资料缺失和检索问题。"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.scope import base_id
from app.db.models import Conversation, Message, MessageFeedback, MessageRole, User
from app.services import audit


async def submit(
    session: AsyncSession,
    *,
    user_id: UUID,
    conversation_id: UUID,
    message_id: UUID,
    rating: str | None,
    reason: str | None = None,
    comment: str | None = None,
) -> None:
    """只能评价自己会话中的回答。rating 为 None 表示撤回。"""
    message = await session.scalar(
        select(Message)
        .join(Conversation)
        .where(
            Message.id == message_id,
            Message.role == MessageRole.ASSISTANT,
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
            Conversation.library_id == base_id.get(),
        )
    )
    if message is None:
        raise NotFoundError("回答不存在")
    if rating is None:
        existing = await session.get(MessageFeedback, message_id)
        if existing:
            await session.delete(existing)
    else:
        values = dict(
            rating=rating,
            reason=reason if rating == "down" else None,
            comment=(comment or "").strip() or None if rating == "down" else None,
        )
        # 连续点击会产生并发请求，用 upsert 避免主键冲突。改评后需要重新处理
        await session.execute(
            insert(MessageFeedback)
            .values(
                message_id=message_id,
                user_id=user_id,
                library_id=base_id.get(),
                **values,
            )
            .on_conflict_do_update(
                index_elements=[MessageFeedback.message_id],
                set_={**values, "resolved_at": None, "created_at": func.now()},
            )
        )
    await session.commit()


async def ratings(session: AsyncSession, message_ids: list[UUID]) -> dict[UUID, str]:
    if not message_ids:
        return {}
    rows = await session.execute(
        select(MessageFeedback.message_id, MessageFeedback.rating).where(
            MessageFeedback.message_id.in_(message_ids)
        )
    )
    return dict(rows.tuples().all())


async def page(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
    rating: str | None = None,
    resolved: bool | None = None,
) -> tuple[list[dict], int]:
    where = [MessageFeedback.library_id == base_id.get()]
    if rating:
        where.append(MessageFeedback.rating == rating)
    if resolved is not None:
        where.append(
            MessageFeedback.resolved_at.is_not(None)
            if resolved
            else MessageFeedback.resolved_at.is_(None)
        )
    total = await session.scalar(
        select(func.count(MessageFeedback.message_id)).where(*where)
    )
    # 被评价的回答之前最近的一条提问
    asked = (
        select(Message.content)
        .where(
            Message.conversation_id == Conversation.id,
            Message.role == MessageRole.USER,
        )
        .correlate(Conversation)
    )
    answer = Message.__table__.alias("answer")
    question = (
        asked.where(Message.created_at <= answer.c.created_at)
        .order_by(Message.created_at.desc())
        .limit(1)
        .correlate(Conversation, answer)
        .scalar_subquery()
    )
    rows = await session.execute(
        select(
            MessageFeedback,
            answer.c.content.label("answer"),
            question.label("question"),
            User.display_name,
        )
        .join(answer, answer.c.id == MessageFeedback.message_id)
        .join(Conversation, Conversation.id == answer.c.conversation_id)
        .join(User, User.id == MessageFeedback.user_id)
        .where(*where)
        .order_by(MessageFeedback.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [
        dict(
            message_id=item.message_id,
            created_at=item.created_at,
            rating=item.rating,
            reason=item.reason,
            comment=item.comment,
            resolved_at=item.resolved_at,
            user=name,
            question=asked_text or "",
            answer=answer_text,
        )
        for item, answer_text, asked_text, name in rows
    ], int(total or 0)


async def resolve(session: AsyncSession, message_id: UUID, done: bool) -> None:
    item = await session.get(MessageFeedback, message_id)
    if item is None or item.library_id != base_id.get():
        raise NotFoundError("反馈不存在")
    if item.rating != "down":
        raise ValidationError("只有“没有帮助”的反馈需要处理")
    item.resolved_at = datetime.now(UTC) if done else None
    if done:
        audit.record(session, "feedback.resolve", target_id=message_id)
    await session.commit()

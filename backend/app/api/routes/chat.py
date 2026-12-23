"""问答 API：会话创建 / 列表 / 删除、历史拉取、SSE 流式问答。

所有端点要求 CurrentUser；会话按 user_id 隔离。
"""

from collections.abc import AsyncIterable
from contextlib import aclosing
from uuid import UUID
import time

import anyio
from app.core.metrics import begin, finish
from app.core.scope import strategy
from app.services.usage import save_trace
from app.services.library import still_allowed

from fastapi import APIRouter, Query, Response
from fastapi.responses import EventSourceResponse
from fastapi.sse import ServerSentEvent

from app.api.deps import CurrentUser, DbSession, QuestionQuota
from app.api.schemas.chat import (
    ChatRequest,
    ConversationCreate,
    ConversationDetail,
    ConversationListItem,
    ConversationPage,
    ConversationRead,
    ConversationRename,
    FeedbackSubmit,
    MessageRead,
)
from app.services import feedback
from app.services.chat_service import ChatService
from app.services.permission_service import compute_user_permission_tags

router = APIRouter(prefix="/conversations", tags=["chat"])

# 正文按小段连续下发，逐段查库没有必要。其他事件仍逐个复核权限
_RECHECK_SECONDS = 0.5


@router.post(
    "",
    response_model=ConversationRead,
    status_code=201,
    operation_id="createConversation",
)
async def create_conversation(
    user: CurrentUser,
    payload: ConversationCreate,
    session: DbSession,
) -> ConversationRead:
    service = ChatService(session)
    conversation = await service.create_conversation(
        user_id=user.id, title=payload.title
    )
    return ConversationRead.model_validate(conversation)


@router.get(
    "",
    response_model=ConversationPage,
    operation_id="listConversations",
    summary="按更新时间倒序分页列出当前用户的会话",
)
async def list_conversations(
    user: CurrentUser,
    session: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None, max_length=100, description="搜索标题和自己的提问"),
) -> ConversationPage:
    service = ChatService(session)
    items, total = await service.list_conversations(
        page=page, page_size=page_size, user_id=user.id, query=q
    )
    return ConversationPage(
        items=[
            ConversationListItem(
                id=conv.id,
                title=conv.title,
                updated_at=conv.updated_at,
                message_count=count,
            )
            for conv, count in items
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{conversation_id}",
    response_model=ConversationDetail,
    operation_id="getConversation",
)
async def get_conversation(
    user: CurrentUser,
    conversation_id: UUID,
    session: DbSession,
) -> ConversationDetail:
    """返回会话本身 + 全部历史消息（含引用）。"""
    service = ChatService(session)
    conversation, messages = await service.list_messages(
        conversation_id, user_id=user.id, tags=compute_user_permission_tags(user)
    )
    rated = await feedback.ratings(
        session, [m.id for m in messages if m.role == "assistant"]
    )
    return ConversationDetail(
        conversation=ConversationRead.model_validate(conversation),
        messages=[MessageRead.from_orm(m, rated.get(m.id)) for m in messages],
    )


@router.patch(
    "/{conversation_id}",
    response_model=ConversationRead,
    operation_id="renameConversation",
)
async def rename_conversation(
    user: CurrentUser,
    conversation_id: UUID,
    payload: ConversationRename,
    session: DbSession,
) -> ConversationRead:
    conversation = await ChatService(session).rename_conversation(
        conversation_id, payload.title, user_id=user.id
    )
    return ConversationRead.model_validate(conversation)


@router.put(
    "/{conversation_id}/messages/{message_id}/feedback",
    status_code=204,
    operation_id="submitFeedback",
)
async def submit_feedback(
    user: CurrentUser,
    conversation_id: UUID,
    message_id: UUID,
    payload: FeedbackSubmit,
    session: DbSession,
) -> None:
    await feedback.submit(
        session,
        user_id=user.id,
        conversation_id=conversation_id,
        message_id=message_id,
        **payload.model_dump(),
    )


@router.delete(
    "/{conversation_id}",
    status_code=204,
    operation_id="deleteConversation",
)
async def delete_conversation(
    user: CurrentUser,
    conversation_id: UUID,
    session: DbSession,
) -> Response:
    service = ChatService(session)
    await service.delete_conversation(conversation_id, user_id=user.id)
    return Response(status_code=204)


@router.post(
    "/{conversation_id}/chat",
    operation_id="streamChat",
    response_class=EventSourceResponse,
)
async def stream_chat(
    user: CurrentUser,
    _quota: QuestionQuota,
    conversation_id: UUID,
    payload: ChatRequest,
    session: DbSession,
) -> AsyncIterable[ServerSentEvent]:
    """SSE 流式问答。

    事件协议见 ChatService.stream_answer；任何阶段出错改 yield error。
    前端用 @microsoft/fetch-event-source 接。
    """
    service = ChatService(session)
    mode = payload.mode
    if mode == "auto":
        q = payload.question
        multi_q = q.count("？") + q.count("?") >= 2
        mode = (
            "agent"
            if multi_q
            or len(q) > 28
            or any(
                x in q
                for x in (
                    "对比",
                    "比较",
                    "分别",
                    "分析",
                    "排查",
                    "以及",
                    "同时",
                    "并且",
                    "计算",
                    "同比",
                    "增长",
                    "费用率",
                    "变化",
                    "冲突",
                    "变更",
                    "调整",
                    "审批",
                    "汇总",
                )
            )
            else "graph"
            if any(x in q for x in ("依赖", "关联", "负责", "维护", "上游", "下游"))
            else "hybrid"
        )
    strategy.set(mode)
    start = time.perf_counter()
    record = begin(payload.question, mode)
    tags = compute_user_permission_tags(user)
    ids = {}
    checked = 0.0
    try:
        async with aclosing(
            service.stream_answer(conversation_id, payload.question, current_user=user)
        ) as stream:
            async for item in stream:
                name, data = item["event"], item["data"]
                if name == "message_start":
                    record["cache"] = data["cache_hit"]
                if name == "query_route":
                    record["route"] = data["route"]
                if name == "citations":
                    ids = {
                        UUID(str(c["chunk_id"])): c.get("quote", "")
                        for c in data["citations"]
                        if c.get("chunk_id")
                    }
                    record["selected"] = [str(i) for i in ids]
                now = time.monotonic()
                if name != "token" or now - checked >= _RECHECK_SECONDS:
                    if not await still_allowed(user.id, tags, ids):
                        record["status"] = "revoked"
                        yield ServerSentEvent(
                            event="verify_result",
                            data={
                                "verified": False,
                                "replacement_answer": "权限或来源已变更，回答已中断。",
                                "reason": "访问权限已变更",
                            },
                        )
                        yield ServerSentEvent(
                            event="error",
                            data={"code": "revoked", "message": "权限或来源已变更"},
                        )
                        return
                    checked = now
                if name in ("token", "draft"):
                    first = "first_ms" if name == "token" else "draft_ms"
                    record.setdefault(first, round((time.perf_counter() - start) * 1000))
                if name == "message_end":
                    record.update(status="ok", refused=data["refused"])
                if name == "error":
                    record["status"] = "error"
                yield ServerSentEvent(data=data, event=name)
    finally:
        finish(record, start)
        # 用户停止生成时所在任务已被取消，不加保护这条记录就写不进去
        with anyio.move_on_after(5, shield=True):
            await save_trace(user.id, record)

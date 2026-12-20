"""问答 API：会话创建 / 列表 / 删除、历史拉取、SSE 流式问答。

所有端点要求 CurrentUser；会话按 user_id 隔离。
"""

from collections.abc import AsyncIterable
from uuid import UUID
import time
from app.core.metrics import begin, finish
from app.core.scope import strategy
from app.db.models import QueryTrace
from app.db.session import AsyncSessionLocal
from app.services.library import still_allowed

from fastapi import APIRouter, Query, Response
from fastapi.responses import EventSourceResponse
from fastapi.sse import ServerSentEvent

from app.api.deps import CurrentUser, DbSession, RateLimited
from app.api.schemas.chat import (
    ChatRequest,
    ConversationCreate,
    ConversationDetail,
    ConversationListItem,
    ConversationPage,
    ConversationRead,
    MessageRead,
)
from app.services.chat_service import ChatService
from app.services.permission_service import compute_user_permission_tags

router = APIRouter(prefix="/conversations", tags=["chat"])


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
) -> ConversationPage:
    service = ChatService(session)
    items, total = await service.list_conversations(
        page=page, page_size=page_size, user_id=user.id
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
    return ConversationDetail(
        conversation=ConversationRead.model_validate(conversation),
        messages=[MessageRead.from_orm(m) for m in messages],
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
    _rate_limit: RateLimited,
    conversation_id: UUID,
    payload: ChatRequest,
    session: DbSession,
) -> AsyncIterable[ServerSentEvent]:
    """SSE 流式问答。

    事件协议：message_start → query_route → agent_steps → citations → token...
              → [verify_result] → message_end；任何阶段出错改 yield error。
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
            if any(
                x in q for x in ("依赖", "关联", "负责", "维护", "上游", "下游")
            )
            else "hybrid"
        )
    strategy.set(mode)
    start = time.perf_counter()
    record = begin(payload.question, mode)
    tags = compute_user_permission_tags(user)
    ids = set()
    try:
        stream = service.stream_answer(
            conversation_id, payload.question, current_user=user
        )
        async for item in stream:
            name, data = item["event"], item["data"]
            if name == "message_start":
                record["cache"] = data["cache_hit"]
            if name == "query_route":
                record["route"] = data["route"]
            if name == "citations":
                ids = {
                    UUID(str(c["chunk_id"]))
                    for c in data["citations"]
                    if c.get("chunk_id")
                }
                record["selected"] = [str(i) for i in ids]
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
                await stream.aclose()
                return
            if name == "token":
                record.setdefault(
                    "first_ms", round((time.perf_counter() - start) * 1000)
                )
            if name == "message_end":
                record.update(status="ok", refused=data["refused"])
            if name == "error":
                record["status"] = "error"
            yield ServerSentEvent(data=data, event=name)
    finally:
        finish(record, start)
        async with AsyncSessionLocal() as log:
            log.add(QueryTrace(user_id=user.id, payload=record))
            await log.commit()

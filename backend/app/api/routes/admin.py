"""管理员视图：操作日志、回答反馈、用量、系统状态。"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentAdmin, DbSession
from app.api.schemas.admin import (
    AuditActionRead,
    AuditPage,
    AuditRead,
    FeedbackPage,
    FeedbackResolve,
    SystemStatus,
    UsageRead,
)
from app.db.session import AsyncSessionLocal
from app.services import audit, feedback, system_status, usage

router = APIRouter(prefix="/admin", tags=["admin"])


def _audit_filters(
    action: str | None = Query(None, max_length=64),
    actor_id: UUID | None = None,
    q: str | None = Query(None, max_length=100),
    since: datetime | None = None,
    until: datetime | None = None,
) -> dict:
    return dict(action=action, actor_id=actor_id, query=q, since=since, until=until)


AuditFilters = Annotated[dict, Depends(_audit_filters)]


@router.get(
    "/audit/actions",
    response_model=list[AuditActionRead],
    operation_id="listAuditActions",
)
async def audit_actions(_: CurrentAdmin) -> list[AuditActionRead]:
    return [AuditActionRead(action=k, label=v) for k, v in audit.ACTIONS.items()]


@router.get("/audit", response_model=AuditPage, operation_id="listAuditLogs")
async def audit_logs(
    _: CurrentAdmin,
    session: DbSession,
    filters: AuditFilters,
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(50, ge=1, le=100),
) -> AuditPage:
    rows, total = await audit.page(session, page=page, page_size=page_size, **filters)
    return AuditPage(
        items=[
            AuditRead.model_validate(
                {
                    **{c.name: getattr(r, c.name) for c in r.__table__.columns},
                    "label": audit.ACTIONS.get(r.action, r.action),
                }
            )
            for r in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/audit/export", operation_id="exportAuditLogs")
async def export_audit(
    _: CurrentAdmin, session: DbSession, filters: AuditFilters
) -> StreamingResponse:
    audit.record(session, "audit.export")
    await session.commit()

    async def rows():
        # 请求级会话在响应开始后即关闭，流式读取需要自己的会话
        async with AsyncSessionLocal() as reader:
            async for text in audit.export_csv(reader, **filters):
                yield text

    return StreamingResponse(
        rows(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="audit.csv"'},
    )


@router.get("/feedback", response_model=FeedbackPage, operation_id="listFeedback")
async def list_feedback(
    _: CurrentAdmin,
    session: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    rating: Literal["up", "down"] | None = None,
    resolved: bool | None = None,
) -> FeedbackPage:
    items, total = await feedback.page(
        session, page=page, page_size=page_size, rating=rating, resolved=resolved
    )
    return FeedbackPage(items=items, total=total, page=page, page_size=page_size)


@router.patch(
    "/feedback/{message_id}", status_code=204, operation_id="resolveFeedback"
)
async def resolve_feedback(
    message_id: UUID, payload: FeedbackResolve, _: CurrentAdmin, session: DbSession
) -> None:
    await feedback.resolve(session, message_id, payload.resolved)


@router.get("/usage", response_model=UsageRead, operation_id="getUsage")
async def get_usage(
    _: CurrentAdmin, session: DbSession, days: int = Query(30, ge=1, le=366)
) -> UsageRead:
    return UsageRead(
        **await usage.summary(session, days=days),
        modes=await usage.by_mode(session, days=days),
        users=await usage.by_user(session, days=days),
    )


@router.get("/status", response_model=SystemStatus, operation_id="getSystemStatus")
async def status(
    _: CurrentAdmin, session: DbSession, request: Request
) -> SystemStatus:
    # Nginx 按外层代理传来的协议转发，浏览器地址栏的协议以此为准
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    return SystemStatus(
        **await system_status.overview(session, https=scheme == "https")
    )

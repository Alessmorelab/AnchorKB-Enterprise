"""管理员视图的请求与响应。"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class AuditActionRead(BaseModel):
    action: str
    label: str


class AuditRead(BaseModel):
    id: int
    created_at: datetime
    actor_id: UUID | None
    actor_name: str
    action: str
    label: str
    target_id: str | None
    target_name: str | None
    library_id: int | None
    ip: str | None
    detail: dict


class AuditPage(BaseModel):
    items: list[AuditRead]
    total: int
    page: int
    page_size: int


class FeedbackRead(BaseModel):
    message_id: UUID
    created_at: datetime
    rating: Literal["up", "down"]
    reason: str | None
    comment: str | None
    resolved_at: datetime | None
    user: str
    question: str
    answer: str


class FeedbackPage(BaseModel):
    items: list[FeedbackRead]
    total: int
    page: int
    page_size: int


class FeedbackResolve(BaseModel):
    resolved: bool


class DailyUsage(BaseModel):
    date: str
    count: int
    tokens: int


class UserUsage(BaseModel):
    user_id: UUID | None
    username: str | None
    display_name: str
    questions: int
    refused: int
    tokens: int
    cost: float | None
    last_at: datetime


class ModeUsage(BaseModel):
    mode: str
    count: int
    latency: int | None


class UsageRead(BaseModel):
    requests: int
    completed: int
    failures: int
    refused: int
    cache: int
    tokens: int
    costs: float | None
    latency: int | None
    p95: int | None
    daily: list[DailyUsage]
    modes: list[ModeUsage]
    users: list[UserUsage]


class ComponentStatus(BaseModel):
    name: str
    state: Literal["ok", "error"]
    detail: str
    ms: int


class CheckItem(BaseModel):
    name: str
    ok: bool
    detail: str


class QueueStatus(BaseModel):
    waiting: int
    running: int
    failed_today: int


class SystemStatus(BaseModel):
    components: list[ComponentStatus]
    queue: QueueStatus
    checks: list[CheckItem]
    users: int
    schema_version: str
    retention: dict[str, int]

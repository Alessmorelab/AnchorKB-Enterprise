"""FastAPI 依赖项汇总。

引入认证依赖：
- DbSession：请求级数据库 session
- AccountUser：只确认身份，待改密的用户也能通过
- SessionUser：在 AccountUser 基础上排除 API 密钥
- CurrentUser：已改密且有当前知识库的访问权
- CurrentAdmin：在 CurrentUser 基础上要求管理员，且排除 API 密钥
"""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.chat import ChatRequest
from app.core.config import settings
from app.core.exceptions import PasswordChangeRequiredError, PermissionDeniedError
from app.core.rate_limiter import get_rate_limiter, spend_daily_question
from app.core.scope import access, credential
from app.db.models import User
from app.db.session import get_session
from app.services.credentials import resolve_user
from app.services.library import authorize
from app.services.permission_service import is_admin


async def get_account_user(
    session: Annotated[AsyncSession, Depends(get_session)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> User:
    """只确认身份，用于 /auth 与 /account。待改密的用户也能通过，否则无法改密。

    每个请求都重新查库，角色、状态、令牌版本变更后立即生效。
    """
    return await resolve_user(session, authorization)


async def get_session_user(
    user: Annotated[User, Depends(get_account_user)],
) -> User:
    """账号安全操作只接受页面登录。泄露的 API 密钥不能改密码，也不能再造密钥。"""
    if credential.get() != "session":
        raise PermissionDeniedError("API 密钥不能执行此操作，请在页面中登录")
    return user


async def get_current_user(
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(get_account_user)],
    library_id: Annotated[int, Header(alias="X-KB-ID")] = 1,
) -> User:
    if user.must_change_password:
        raise PasswordChangeRequiredError()
    await authorize(session, user, library_id)
    return user


async def get_current_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    """仅 admin 可通过。普通用户 403。"""
    if not is_admin(user):
        raise PermissionDeniedError("仅管理员可访问")
    if credential.get() != "session":
        raise PermissionDeniedError("API 密钥不能执行管理操作，请在页面中登录")
    return user


async def enforce_rate_limit(
    user: Annotated[User, Depends(get_current_user)],
) -> None:
    """滑动窗口限流：按 user_id 维度，每分钟最多 RATE_LIMIT_PER_MINUTE 次。

    挂载在 chat / upload / reindex 等写接口；读接口（list / get）不挂以避免
    前端列表 3s 轮询触发误伤。
    """
    if not settings.rate_limit_enabled:
        return
    await get_rate_limiter().check(f"user:{user.id}")


async def enforce_question_quota(
    user: Annotated[User, Depends(get_current_user)],
    _: Annotated[None, Depends(enforce_rate_limit)],
    session: Annotated[AsyncSession, Depends(get_session)],
    conversation_id: UUID,
    payload: ChatRequest,
) -> str:
    """保留每分钟限流。仅可能进入模型或检索的请求扣每日额度，超限仍返回 HTTP 429。"""
    from app.agent.routing import classify_conversational_intent
    from app.db.repositories.conversation_repo import ConversationRepository
    from app.services.permission_service import compute_user_permission_tags
    from app.workflows.nodes.load_context import load_context

    label = classify_conversational_intent(payload.question)
    if label == "clarify":
        repo = ConversationRepository(session)
        if await repo.get(conversation_id, user_id=user.id):
            history = await load_context(
                {
                    "conversation_id": conversation_id,
                    "permissions": compute_user_permission_tags(user),
                },
                session,
            )
            if history["chat_history"]:
                label = None
    if label is None:
        await spend_daily_question(user.id)
    return label or "business"


DbSession = Annotated[AsyncSession, Depends(get_session)]
AccountUser = Annotated[User, Depends(get_account_user)]
SessionUser = Annotated[User, Depends(get_session_user)]
CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_editor(user: CurrentUser):
    if access.get() == "reader":
        raise PermissionDeniedError("只读成员不可编辑")
    return user


async def get_manager(user: CurrentUser):
    if access.get() not in ("owner", "manager"):
        raise PermissionDeniedError()
    return user


Editor = Annotated[User, Depends(get_editor)]
Manager = Annotated[User, Depends(get_manager)]
CurrentAdmin = Annotated[User, Depends(get_current_admin)]
RateLimited = Annotated[None, Depends(enforce_rate_limit)]
QuestionQuota = Annotated[str, Depends(enforce_question_quota)]

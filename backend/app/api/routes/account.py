"""当前用户自己的账号：改密、退出全部设备、API 密钥、用量。"""

from uuid import UUID

from fastapi import APIRouter, Response

from app.api.deps import AccountUser, DbSession, SessionUser
from app.api.schemas.account import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyRead,
    PasswordChange,
    QuotaRead,
    SessionToken,
)
from app.core.config import settings
from app.core.exceptions import PasswordChangeRequiredError
from app.core.rate_limiter import daily_questions_used, guard_password_change
from app.services import credentials
from app.services.auth_service import AuthService

router = APIRouter(prefix="/account", tags=["account"])


@router.post("/password", response_model=SessionToken, operation_id="changePassword")
async def change_password(
    payload: PasswordChange, user: SessionUser, session: DbSession
) -> SessionToken:
    """改密后其他设备全部下线，当前页面用返回的新令牌继续使用。"""
    await guard_password_change(user.id)
    service = AuthService(session)
    await service.change_password(user, payload.current_password, payload.new_password)
    return SessionToken(access_token=service.issue_token(user))


@router.post(
    "/sessions/revoke", response_model=SessionToken, operation_id="revokeSessions"
)
async def revoke_sessions(user: SessionUser, session: DbSession) -> SessionToken:
    service = AuthService(session)
    await service.revoke_sessions(user)
    return SessionToken(access_token=service.issue_token(user))


@router.get("/quota", response_model=QuotaRead, operation_id="getQuota")
async def quota(user: AccountUser) -> QuotaRead:
    limit = settings.daily_question_limit
    return QuotaRead(
        daily_limit=limit, used=await daily_questions_used(user.id) if limit else 0
    )


@router.get("/keys", response_model=list[ApiKeyRead], operation_id="listApiKeys")
async def list_keys(user: SessionUser, session: DbSession) -> list[ApiKeyRead]:
    return [
        ApiKeyRead.model_validate(k)
        for k in await credentials.list_keys(session, user.id)
    ]


@router.post(
    "/keys", response_model=ApiKeyCreated, status_code=201, operation_id="createApiKey"
)
async def create_key(
    payload: ApiKeyCreate, user: SessionUser, session: DbSession
) -> ApiKeyCreated:
    """明文只在这里返回一次，之后无法再查看。"""
    if user.must_change_password:
        raise PasswordChangeRequiredError()
    key, token = await credentials.create_key(
        session, user, name=payload.name, days=payload.expires_in_days
    )
    return ApiKeyCreated(**ApiKeyRead.model_validate(key).model_dump(), token=token)


@router.delete("/keys/{key_id}", status_code=204, operation_id="revokeApiKey")
async def revoke_key(key_id: UUID, user: SessionUser, session: DbSession) -> Response:
    await credentials.revoke_key(session, user.id, key_id)
    return Response(status_code=204)

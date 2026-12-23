"""认证路由：登录、获取当前用户信息。"""

from fastapi import APIRouter, Request

from app.api.deps import AccountUser, DbSession
from app.api.schemas.auth import LoginRequest, LoginResponse, MeResponse, UserRead
from app.core.exceptions import UnauthorizedError
from app.core.rate_limiter import clear_login_attempts, guard_login
from app.services.auth_service import AuthService
from app.services.permission_service import compute_user_permission_tags, is_admin

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse, operation_id="login")
async def login(
    payload: LoginRequest, request: Request, session: DbSession
) -> LoginResponse:
    # 反向代理后的真实地址由 uvicorn 按 FORWARDED_ALLOW_IPS 还原
    client_ip = request.client.host if request.client else "unknown"
    await guard_login(payload.username, client_ip)
    service = AuthService(session)
    user = await service.authenticate(payload.username, payload.password)
    if user is None:
        # 统一文案，避免侧信道枚举用户名 vs 密码
        raise UnauthorizedError("用户名或密码错误")
    await clear_login_attempts(payload.username, client_ip)
    token = AuthService.issue_token(user)
    return LoginResponse(
        access_token=token,
        user=UserRead.model_validate(user),
        permission_tags=compute_user_permission_tags(user),
        is_admin=is_admin(user),
    )


@router.get("/me", response_model=MeResponse, operation_id="getCurrentUser")
async def me(user: AccountUser) -> MeResponse:
    """前端启动时 / 路由切换时拉一次，保证角色变更后立即生效。"""
    return MeResponse(
        user=UserRead.model_validate(user),
        permission_tags=compute_user_permission_tags(user),
        is_admin=is_admin(user),
    )

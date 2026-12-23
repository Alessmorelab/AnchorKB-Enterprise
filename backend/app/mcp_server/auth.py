"""MCP 工具的鉴权 helper。

客户端通过 `Authorization: Bearer <凭证>` 访问。凭证可以是用户在“账号”页创建的
API 密钥（推荐，可设有效期并随时撤销），也可以是登录接口签发的令牌。

实现说明：
- Streamable HTTP 模式下，starlette 的 Request 已经被 SDK 透传到
  `ctx.request_context.request`（参考 GitHub
  modelcontextprotocol/python-sdk#750 的 closing answer）
- 所有失败路径统一抛 `ToolError`，由 SDK 包装成 CallToolResult{isError: true}
  返回给外部 Agent；不区分"token 缺失 / 签名错 / 用户禁用"细节，避免侧信道
"""

from mcp.server.fastmcp import Context
from mcp.server.fastmcp.exceptions import ToolError

from app.core.exceptions import AppException, PasswordChangeRequiredError
from app.db.models import User
from app.db.session import AsyncSessionLocal
from app.services.credentials import resolve_user
from app.services.library import authorize
from app.services.permission_service import is_admin


async def resolve_current_user(ctx: Context) -> User:
    """从 MCP Context 取出 Bearer token 并查到活跃用户。

    与 REST `get_current_user` 行为完全一致；唯一区别是失败时抛
    `ToolError` 而不是 HTTP 401：MCP 协议没有 401 概念，错误信息走
    工具结果通道返回。
    """
    request = getattr(ctx.request_context, "request", None)
    if request is None:
        # stdio / 其他无 HTTP 上下文的传输模式：项目只提供 streamable HTTP
        raise ToolError("当前传输不支持鉴权")

    try:
        async with AsyncSessionLocal() as session:
            user = await resolve_user(session, request.headers.get("authorization"))
            if user.must_change_password:
                raise PasswordChangeRequiredError("请先在页面中设置新密码")
            await authorize(session, user, int(request.headers.get("x-kb-id", "1")))
    except ValueError as exc:
        raise ToolError("X-KB-ID 必须是知识库编号") from exc
    except AppException as exc:
        raise ToolError(exc.message) from exc
    return user


def require_admin(user: User) -> None:
    """admin-only 工具入口处调用；非 admin 直接 ToolError。"""
    if not is_admin(user):
        raise ToolError("仅管理员可调用此工具")

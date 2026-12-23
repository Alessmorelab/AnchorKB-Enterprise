"""FastAPI 应用入口。"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.error_handlers import register_error_handlers
from app.api.routes import (
    account,
    admin,
    auth,
    chat,
    documents,
    evaluations,
    health,
    knowledge,
    libraries,
    ops,
    roles,
    users,
)
from app.core.config import settings
from app.core.http_context import RequestContextMiddleware
from app.core.logging import configure_logging, get_logger
from app.core.observability import configure_observability
from app.db.seed import seed_default_admin
from app.ingestion.recovery import recovery_loop
from app.mcp_server import knowledge_mcp


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """应用生命周期钩子：启动时做种子初始化，启动期间维护 MCP session manager。

    `mcp.session_manager.run()` 是 FastMCP streamable HTTP 必须的后台任务组，
    没有它工具调用会因 ASGI scope 缺失抛 RuntimeError；与 lifespan 绑定保证
    应用退出时干净收尾。
    """
    if len(settings.jwt_secret) < 32:
        raise RuntimeError("JWT_SECRET 至少需要 32 个字符")
    await seed_default_admin()

    recovery = asyncio.create_task(recovery_loop())
    try:
        async with knowledge_mcp.session_manager.run():
            yield
    finally:
        recovery.cancel()
        with suppress(asyncio.CancelledError):
            await recovery


def create_app() -> FastAPI:
    configure_logging()
    configure_observability()
    logger = get_logger(__name__)

    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )

    # 后添加的在最外层，跨域预检和被拒绝的请求也会记入日志
    app.add_middleware(RequestContextMiddleware)

    register_error_handlers(app)
    app.include_router(account.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    app.include_router(libraries.router, prefix="/api")
    app.include_router(ops.router, prefix="/api")
    app.include_router(health.router, prefix="/api")
    app.include_router(knowledge.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(users.router, prefix="/api")
    app.include_router(roles.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(chat.router, prefix="/api")
    app.include_router(evaluations.router, prefix="/api")

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        """Prometheus 采集地址。Nginx 只转发 /api 与 /mcp，外网访问不到这里。"""
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    # MCP Server 同进程挂载到 /mcp：外部 Agent 用 Streamable HTTP transport 调用，
    # 鉴权复用 Authorization: Bearer JWT
    app.mount("/mcp", knowledge_mcp.streamable_http_app(), name="mcp")

    logger.info("app initialized: %s", settings.app_name)
    return app


app = create_app()

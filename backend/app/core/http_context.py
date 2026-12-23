"""为每个请求建立编号、来源地址、访问日志和指标。

直接实现 ASGI 接口。BaseHTTPMiddleware 会缓冲流式响应，不适合问答的 SSE。
"""

import re
import time
from uuid import uuid4

from app.core.logging import get_logger
from app.core.scope import client_ip, request_id
from app.core.telemetry import HTTP_LATENCY, HTTP_REQUESTS

logger = get_logger("app.access")

_VALID_ID = re.compile(rb"^[A-Za-z0-9_-]{8,64}$")
# 探活请求每几秒一次，写入日志只会淹没有用信息
_QUIET = ("/api/health", "/metrics")


class RequestContextMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # 上游传来的编号会进入日志，只接受限定字符，防止伪造日志行
        given = dict(scope["headers"]).get(b"x-request-id", b"")
        rid = given.decode() if _VALID_ID.match(given) else uuid4().hex[:16]
        request_id.set(rid)
        client = scope.get("client")
        client_ip.set(client[0] if client else None)

        status = 500
        start = time.perf_counter()

        async def send_with_id(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {
                    **message,
                    "headers": [
                        *message.get("headers", []),
                        (b"x-request-id", rid.encode()),
                    ],
                }
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            seconds = time.perf_counter() - start
            path = scope["path"]
            # 用路由模板而不是真实路径，否则每个文档编号都会成为一条指标
            route = getattr(scope.get("route"), "path", None)
            if route is None:
                route = "/mcp" if path.startswith("/mcp") else "unmatched"
            method = scope["method"]
            HTTP_REQUESTS.labels(method, route, str(status)).inc()
            HTTP_LATENCY.labels(method, route).observe(seconds)
            if not path.startswith(_QUIET):
                logger.info(
                    "%s %s %s %dms", method, path, status, round(seconds * 1000)
                )

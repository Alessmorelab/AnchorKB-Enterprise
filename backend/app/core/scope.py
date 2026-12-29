"""请求与异步子任务继承库上下文。未指定库的客户端和 MCP 使用兼容库 1。"""

from contextvars import ContextVar
from uuid import UUID

base_id = ContextVar("base_id", default=1)
access = ContextVar("base_role", default="reader")
strategy = ContextVar("strategy", default="agent")
trace = ContextVar("trace", default=None)
# 实时流式推送 Agent 执行步骤的可选 asyncio.Queue；非流式/评测路径为 None
step_sink = ContextVar("step_sink", default=None)

# 评测集级白名单，整套题共用；线上请求不启用，绝不按单题标准答案选文档。
evaluation_docs = ContextVar("evaluation_docs", default=None)

# 单次检索限定的文档，叠加在权限与知识库过滤之上，只会缩小范围。
search_docs = ContextVar("search_docs", default=None)

# 由中间件和鉴权依赖写入，供日志与操作记录使用
request_id = ContextVar("request_id", default="")
client_ip = ContextVar("client_ip", default=None)
actor = ContextVar("actor", default=None)
# 凭证类型：session 为页面登录，key 为 API 密钥
credential = ContextVar("credential", default="session")
# 仅记录密钥行 ID，供长请求输出前复核。页面登录时为 None。
credential_key_id: ContextVar[UUID | None] = ContextVar("credential_key_id", default=None)

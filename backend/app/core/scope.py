"""请求与异步子任务继承库上下文。未指定库的客户端和 MCP 使用兼容库 1。"""

from contextvars import ContextVar

base_id = ContextVar("base_id", default=1)
access = ContextVar("base_role", default="reader")
strategy = ContextVar("strategy", default="agent")
trace = ContextVar("trace", default=None)
# 实时流式推送 Agent 执行步骤的可选 asyncio.Queue；非流式/评测路径为 None
step_sink = ContextVar("step_sink", default=None)

# 评测集级白名单，整套题共用；线上请求不启用，绝不按单题标准答案选文档。
evaluation_docs = ContextVar("evaluation_docs", default=None)

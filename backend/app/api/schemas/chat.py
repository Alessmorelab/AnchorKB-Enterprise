"""问答相关请求 / 响应模型。"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.observability import build_trace_url

MessageRoleValue = Literal["user", "assistant", "system"]
QueryRouteValue = Literal["original", "rewrite", "hyde", "multi_query"]
AgentActionValue = Literal[
    "initial",
    "proceed",
    "rewrite_query",
    "switch_route",
    "refuse",
    "plan",
    "tool_call",
    "reflect",
    "calculate",
    "repair",
    "synthesize",
]


class QueryRouteRead(BaseModel):
    """Query 优化的调试快照。仅 assistant 消息会带，前端用于渲染调试面板。"""

    route: QueryRouteValue
    query: str
    rewritten_query: str | None = None
    hyde_answer: str | None = None
    multi_queries: list[str] | None = None


class AgentStep(BaseModel):
    """Agentic RAG 单步决策 / 工具调用 / 反思观察快照（向后兼容旧历史消息）。"""

    round: int
    action: AgentActionValue
    reason: str
    route: QueryRouteValue = "original"
    query: str = ""
    retrieved_count: int | None = None
    top_score: float | None = None
    sufficient: bool | None = None
    # Agentic RAG v2 扩展观测字段
    tool: str | None = None
    tool_args: dict | None = None
    thought: str | None = None
    sub_goals: list[str] | None = None
    observation: str | None = None
    new_chunks: int | None = None
    pool_size: int | None = None
    duration_ms: int | None = None
    status: str | None = None


class ConversationCreate(BaseModel):
    title: str = Field("新对话", min_length=1, max_length=256)


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=100)


FeedbackReason = Literal["wrong", "incomplete", "source", "refused", "other"]


class FeedbackSubmit(BaseModel):
    """rating 为 null 表示撤回评价。"""

    rating: Literal["up", "down"] | None
    reason: FeedbackReason | None = None
    comment: str | None = Field(default=None, max_length=500)


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationListItem(BaseModel):
    """会话列表元素：侧栏渲染用，比 ConversationRead 多带 message_count。"""

    id: UUID
    title: str
    updated_at: datetime
    message_count: int


class ConversationPage(BaseModel):
    """会话列表分页响应。统一 page/page_size 风格，与第 3 章文档列表一致。"""

    items: list[ConversationListItem]
    total: int
    page: int
    page_size: int


class RetrievalMeta(BaseModel):
    """混合检索调试元数据。

    - sources：该 chunk 命中的检索路（vector / keyword），两路都命中即"混合"
    - *_rank：在该路召回结果中的名次（从 1 开始），用于复盘排序
    - vector_score：cosine similarity，绝对值有意义，做拒答阈值用
    - keyword_score：ts_rank，相对值，跨 query 不可比
    - rrf_score：两路融合分，仅在同一次检索内可比
    - rerank_score：第 8 章 reranker 精排分（qwen3-rerank ∈ [0, 1]）；
      未开启 / 历史消息为 None
    """

    sources: list[str] = Field(default_factory=list)
    graph_path: str | None = None
    graph_hops: int | None = None
    wiki_topic: str | None = None
    wiki_summary: str | None = None
    vector_rank: int | None = None
    vector_score: float | None = None
    keyword_rank: int | None = None
    keyword_score: float | None = None
    rrf_score: float | None = None
    rerank_score: float | None = None


class VerifyResultRead(BaseModel):
    """answer_verifier 校验结果，落库到 messages.extra_metadata.verify_result。

    - verified=True：答案被引用片段支撑；reason 通常为空
    - verified=False：触发拒答替换（service 层覆盖 answer/refused），reason 写入失败原因
    """

    verified: bool
    reason: str | None = None


class CitationRead(BaseModel):
    """assistant 消息引用的 chunk 快照。

    document_id / chunk_id 可能为空（原文档 / chunk 已被删除）。
    """

    id: UUID
    # 与 prompt 中的「片段 N」编号一致；前端渲染 [N] 角标用，避免按数组下标渲染
    # 在历史接口里被 UUID 排序乱序后串号
    ordinal: int
    document_id: UUID | None = None
    chunk_id: UUID | None = None
    document_name: str
    page_no: int | None = None
    quote: str
    # 混合检索调试元数据；历史消息（第 6 章前写入的）没有这个字段，前端按缺失隐藏
    retrieval_meta: RetrievalMeta | None = None

    @classmethod
    def from_orm(cls, citation) -> "CitationRead":  # type: ignore[no-untyped-def]
        return cls(
            id=citation.id,
            ordinal=citation.ordinal,
            document_id=citation.document_id,
            chunk_id=citation.chunk_id,
            document_name=citation.document_name,
            page_no=citation.page_no,
            quote=citation.quote,
            retrieval_meta=_parse_retrieval_meta(citation.retrieval_meta),
        )


def _parse_retrieval_meta(raw: dict | None) -> RetrievalMeta | None:
    """历史消息没有 retrieval_meta，非法/缺失静默返回 None。"""
    if not isinstance(raw, dict):
        return None
    try:
        return RetrievalMeta.model_validate(raw)
    except Exception:
        return None


class MessageRead(BaseModel):
    id: UUID
    role: MessageRoleValue
    content: str
    created_at: datetime
    citations: list[CitationRead] = Field(default_factory=list)
    # assistant 消息的 query 路由调试信息；user / 旧消息为 None
    query_route: QueryRouteRead | None = None
    # Agentic RAG 决策轨迹；user / 旧消息 / 关闭 agent loop 时为 None
    agent_steps: list[AgentStep] | None = None
    # 第 8 章 answer_verifier 校验结果；user / 旧消息 / 拒答路径为 None
    verify_result: VerifyResultRead | None = None
    # LangSmith trace_id；user / 旧消息 / 未启用观测时为 None
    trace_id: str | None = None
    # LangSmith UI 跳转链接，按 LANGSMITH_RUN_URL_PREFIX 拼接；未配置 prefix 时为 None
    # 后端拼好下发，避免把 workspace / org 信息暴露到前端配置
    trace_url: str | None = None
    # 语义缓存：True 表示本条 assistant 消息来自缓存命中（跳过了图和 LLM）
    cache_hit: bool = False
    # 是否因依据不足而未作答。文案会调整，页面不能靠比对正文判断
    refused: bool = False
    # 当前用户对这条回答的评价
    feedback: Literal["up", "down"] | None = None

    @classmethod
    def from_orm(cls, message, feedback=None) -> "MessageRead":  # type: ignore[no-untyped-def]
        is_assistant = message.role == "assistant"
        trace_id = _parse_trace_id(message.extra_metadata) if is_assistant else None
        return cls(
            id=message.id,
            role=message.role,
            feedback=feedback,
            content=message.content,
            created_at=message.created_at,
            citations=[CitationRead.from_orm(c) for c in message.citations]
            if is_assistant
            else [],
            query_route=_parse_query_route(message.extra_metadata)
            if is_assistant
            else None,
            agent_steps=_parse_agent_steps(message.extra_metadata)
            if is_assistant
            else None,
            verify_result=_parse_verify_result(message.extra_metadata)
            if is_assistant
            else None,
            trace_id=trace_id,
            trace_url=build_trace_url(trace_id),
            cache_hit=_parse_cache_hit(message.extra_metadata)
            if is_assistant
            else False,
            refused=is_assistant
            and bool((message.extra_metadata or {}).get("refused")),
        )


def _parse_agent_steps(metadata: dict | None) -> list[AgentStep] | None:
    """从 messages.extra_metadata 解析 agent_steps；缺失 / 非法静默返回 None。"""
    if not metadata:
        return None
    raw = metadata.get("agent_steps")
    if not isinstance(raw, list) or not raw:
        return None
    parsed: list[AgentStep] = []
    for item in raw:
        if not isinstance(item, dict):
            return None
        try:
            parsed.append(AgentStep.model_validate(item))
        except Exception:
            return None
    return parsed


def _parse_query_route(metadata: dict | None) -> QueryRouteRead | None:
    """从 messages.metadata 中提取 query_route 字段。

    历史消息没有这个字段，非法/缺失时静默返回 None，不阻断接口。
    """
    if not metadata:
        return None
    raw = metadata.get("query_route")
    if not isinstance(raw, dict):
        return None
    try:
        return QueryRouteRead.model_validate(raw)
    except Exception:
        return None


def _parse_trace_id(metadata: dict | None) -> str | None:
    """从 messages.extra_metadata 中提取 trace_id。"""
    if not metadata:
        return None
    raw = metadata.get("trace_id")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return raw


def _parse_cache_hit(metadata: dict | None) -> bool:
    """从 messages.extra_metadata 中提取 cache_hit 标记。

    历史消息没有该字段，按 False 处理。
    """
    if not metadata:
        return False
    raw = metadata.get("cache_hit")
    return bool(raw)


def _parse_verify_result(metadata: dict | None) -> VerifyResultRead | None:
    """从 messages.extra_metadata 中提取 verify_result 字段。第 8 章前的历史消息没有。"""
    if not metadata:
        return None
    raw = metadata.get("verify_result")
    if not isinstance(raw, dict):
        return None
    try:
        return VerifyResultRead.model_validate(raw)
    except Exception:
        return None


class ConversationDetail(BaseModel):
    """会话详情：会话本身 + 历史消息（含引用）。"""

    conversation: ConversationRead
    messages: list[MessageRead]


class ChatRequest(BaseModel):
    mode: Literal["auto", "vector", "hybrid", "graph", "agent"] = "auto"
    question: str = Field(min_length=1, max_length=2000)

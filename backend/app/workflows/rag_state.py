"""问答工作流状态定义。

用 TypedDict 而非 Pydantic：节点函数返回 partial dict、由调用方合并到 state，
比 Pydantic 模型逐字段 copy_update 更轻量，且不需要为每次部分更新做校验。
"""

from typing import Literal, TypedDict
from app.llm.answer_verifier import VerifyResult
from uuid import UUID

from app.db.models import Message
from app.retrieval.vector_retriever import RetrievedChunk

# 4 选 1 路由策略：original 不改写、rewrite 改写、hyde 假设答案、multi_query 多子查询
QueryRoute = Literal["original", "rewrite", "hyde", "multi_query"]


class RAGState(TypedDict, total=False):
    # 输入
    conversation_id: UUID
    question: str
    # 有歧义的短问题也需经过首轮规划。
    intent: str
    visible_documents: list[list[str]]
    force_plan: bool
    # 规划器选择的固定追问。此时未执行检索，也未作出拒答判断。
    clarification: str

    # 用户有效权限标签，由 service 在进图前注入
    # 含 "*" 时检索 SQL 不附加权限过滤（admin 视角）；
    # 评测路径传 ["*"] 让评测不被权限拦住
    permissions: list[str]

    # load_context 产出
    chat_history: list[Message]

    # normalize_query 产出（本章 = question）
    query: str

    # 相对时间只解析一次，避免检索、生成与独立复核使用不同年份。
    resolved_question: str

    # route_query 产出
    # route：实际采用的策略；query：覆盖 normalize_query 的透传 query（rewrite/hyde 路径下变成改写文本）
    route: QueryRoute
    rewritten_query: str | None
    hyde_answer: str | None
    multi_queries: list[str] | None

    # retrieve 产出
    retrieved_chunks: list[RetrievedChunk]
    # 是否触发拒答（检索不足）。True 时跳过 generate
    refused: bool

    # Agentic RAG 循环：plan_retrieval / retrieve / observe_context 产出
    agent_steps: list[dict]
    retrieval_round: int
    # observe_context 判定本轮候选是否足够；True 时图走出循环进入 rerank
    context_sufficient: bool
    # Agentic RAG v2：任务拆解、跨轮增量证据池、工具笔记与提前拒答信号
    agent_plan_done: bool
    agent_complexity: str
    agent_force_refuse: bool
    sub_goals: list[str]
    missing_goals: list[str]
    pending_tool_calls: list[dict]
    evidence_pool: dict[str, RetrievedChunk]
    tool_chunk_groups: list[list[str]]
    tool_notes: list[str]
    # 未成功的工具调用说明，以及是否有工具因故障未跑成
    tool_feedback: list[str]
    tool_outage: bool

    # rerank 后基于 Top1 score 的拒答闸门
    # False 时图走向 refuse 节点；True 时图走向 END
    context_is_enough: bool

    # generate 产出
    verdict: "VerifyResult"
    answer: str

    # chat_service 落库后回写
    user_message_id: UUID
    assistant_message_id: UUID

    # LangSmith trace_id：未启用观测 / 取不到 run tree 时为 None
    # 仅由 service 层 stream_answer 进入 @traceable 上下文后写入，节点不感知
    trace_id: str | None

"""normalize_query：基于多轮历史把问题改写成独立完整的检索 query。

为什么把多轮上下文化放在 normalize_query 而不是 route_query：
- normalize_query 是图的入口，让 query 在进入路由 / 决策 / 检索之前就独立完整
- route_query 拿到的就是 contextualize 后的文本，不会因指代不清把"它的发布时间"
  路由成 hyde 这种错配
- 空历史不调用 LLM；在线 Agent 可按业务时区解析相对年份
"""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.scope import strategy
from app.llm.query_rewriter import get_query_rewriter
from app.workflows.rag_state import RAGState


_RELATIVE_YEAR = re.compile(r"前年|去年|今年|明年|后年")


def has_relative_year(question: str) -> bool:
    return bool(_RELATIVE_YEAR.search(question))


def resolve_years(question: str, year: int) -> str:
    """只消解以当前日期为基准的自然年。显式基准年、引用和假设仍由原问题决定。"""
    if re.search(r"(?:19|20)\d{2}|假设|假定|财年|《|“", question):
        return question
    offsets = {"前年": -2, "去年": -1, "今年": 0, "明年": 1, "后年": 2}
    return _RELATIVE_YEAR.sub(lambda m: f"{year + offsets[m[0]]}年", question)


async def normalize_query(state: RAGState) -> RAGState:
    history = state.get("chat_history") or []
    question = state["question"]
    if settings.local_mode:
        return {"query": question}
    if history:
        rewritten = await get_query_rewriter().contextualize(
            question=question, history=history
        )
        return {"query": rewritten}

    if (
        strategy.get() == "agent"
        and settings.agent_loop_enabled
        and has_relative_year(question)
    ):
        query = resolve_years(
            question, datetime.now(ZoneInfo(settings.business_timezone)).year
        )
        return {"query": query, "resolved_question": query}
    return {"query": question}

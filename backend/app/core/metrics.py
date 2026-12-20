"""每次问答的阶段计时、切片排名和服务端报告的用量。"""

import time
from functools import wraps
from langchain_core.callbacks import AsyncCallbackHandler
from app.core.scope import trace
from app.core.config import settings


def begin(question, mode):
    record = dict(
        question=question,
        mode=mode,
        stages=[],
        input=0,
        output=0,
        cache=False,
        refused=False,
        status="interrupted",
    )
    trace.set(record)
    return record


class Usage(AsyncCallbackHandler):
    async def on_llm_end(self, response, **kwargs):
        record = trace.get()
        if record is None:
            return
        for batch in response.generations:
            for gen in batch:
                usage = getattr(gen.message, "usage_metadata", None) or {}
                record["input"] += usage.get("input_tokens", 0)
                record["output"] += usage.get("output_tokens", 0)


# 主流模型参考单价（人民币元 / 百万 Token），若 .env 显式配置了 INPUT/OUTPUT_CNY_PER_MILLION 则优先用配置值
_DEFAULT_CNY_PER_MILLION: dict[str, tuple[float, float]] = {
    "qwen4-35b-a3b": (1.2, 4.8),
    "qwen-plus": (0.8, 2.0),
    "qwen-max": (2.4, 9.6),
    "qwen3-max": (2.4, 9.6),
    "qwen-turbo": (0.3, 0.6),
    "deepseek-v3": (2.0, 8.0),
    "gpt-4o": (18.0, 72.0),
}


def resolve_unit_prices() -> tuple[float | None, float | None]:
    if settings.local_mode:
        return None, None
    if (
        settings.input_cny_per_million is not None
        and settings.output_cny_per_million is not None
    ):
        return settings.input_cny_per_million, settings.output_cny_per_million
    model = (settings.chat_model or "").strip().lower()
    for prefix, prices in _DEFAULT_CNY_PER_MILLION.items():
        if model.startswith(prefix):
            return prices
    return (1.0, 3.0)


def finish(record, start):
    record["latency"] = round((time.perf_counter() - start) * 1000)
    a, b = resolve_unit_prices()
    if a is not None and b is not None:
        record["cost"] = round((a * record["input"] + b * record["output"]) / 1e6, 6)


def stage(label, start, hits=(), **extra):
    record = trace.get()
    if record is not None:
        record["stages"].append(
            dict(
                name=label,
                ms=round((time.perf_counter() - start) * 1000, 2),
                hits=[
                    dict(
                        id=str(h.chunk_id),
                        doc=str(h.document_id),
                        rank=i,
                        sources=list(h.sources),
                        score=round(
                            h.rerank_score if h.rerank_score is not None else h.score, 5
                        ),
                    )
                    for i, h in enumerate(hits, 1)
                ],
                **extra,
            )
        )


def timed(fn):
    @wraps(fn)
    async def wrapped(state):
        start = time.perf_counter()
        result = await fn(state)
        stage(fn.__name__, start, result.get("retrieved_chunks", []))
        return result

    return wrapped

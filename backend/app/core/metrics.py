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


def finish(record, start):
    record["latency"] = round((time.perf_counter() - start) * 1000)
    a, b = settings.input_cny_per_million, settings.output_cny_per_million
    if a is not None and b is not None:
        record["cost"] = (a * record["input"] + b * record["output"]) / 1e6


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

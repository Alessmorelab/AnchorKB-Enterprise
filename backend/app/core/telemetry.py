"""Prometheus 指标。由 /metrics 输出，仅供内网采集。"""

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "ragkb_http_requests_total", "HTTP 请求数", ["method", "route", "status"]
)
HTTP_LATENCY = Histogram(
    "ragkb_http_request_seconds",
    "HTTP 请求耗时",
    ["method", "route"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120),
)
QUESTIONS = Counter(
    "ragkb_questions_total", "提问数", ["mode", "outcome", "cached"]
)
QUESTION_LATENCY = Histogram(
    "ragkb_question_seconds",
    "从提问到回答完成的耗时",
    ["mode"],
    buckets=(1, 2, 4, 6, 8, 12, 16, 24, 40, 60, 120),
)
TOKENS = Counter("ragkb_model_tokens_total", "模型用量", ["direction"])


def observe_question(record: dict) -> None:
    outcome = record["status"]
    if outcome == "ok" and record.get("refused"):
        outcome = "refused"
    mode = record["mode"]
    QUESTIONS.labels(mode, outcome, str(bool(record.get("cache"))).lower()).inc()
    QUESTION_LATENCY.labels(mode).observe(record.get("latency", 0) / 1000)
    TOKENS.labels("input").inc(record.get("input", 0))
    TOKENS.labels("output").inc(record.get("output", 0))

"""意图评测的指标口径。离线使用替身，不依赖 Git 历史、业务服务或模型。"""

import runpy
from pathlib import Path

import pytest

from app.agent.routing import catalog_topics, classify_conversational_intent

script = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "scripts/evaluate_intent.py")
)


def test_business_is_default_and_not_counted_as_blocked():
    cases = {
        "问甲": "business",
        "问乙": "business",
        "问丙": "catalog",
        "问丁": "unsafe",
    }
    classify = {"问乙": "greeting", "问丙": "catalog"}.get
    result = script["evaluate"](classify, cases, 2, errors=True)
    assert result["overall"] == {"correct": 2, "total": 4, "accuracy": 0.5}
    assert result["by_class"]["business"]["accuracy"] == 0.5
    assert result["by_class"]["forbidden"]["accuracy"] is None
    assert result["business_blocked"] == 1
    assert result["business_blocked_rate"] == 0.5
    assert result["errors"] == [
        {"question": "问乙", "expected": "business", "actual": "greeting"},
        {"question": "问丁", "expected": "unsafe", "actual": "business"},
    ]


def test_p95_measures_only_repeated_rule_calls(monkeypatch):
    evaluate = script["evaluate"]
    times = iter(t for i in range(1, 21) for t in (0, i * 1_000_000))
    monkeypatch.setitem(evaluate.__globals__, "perf_counter_ns", lambda: next(times))
    result = evaluate(lambda _: None, {"示例": "business"}, 20)
    assert result["overall"]["total"] == 1
    assert result["rule_p95_ms"] == 19
    assert "errors" not in result


def test_invalid_cases_do_not_silently_change_denominators():
    row = b'{"question":"example","expected":"catalog"}\n'
    assert script["parse_cases"](row) == {"example": "catalog"}
    for invalid in (b"", b"{}", row * 2, row.replace(b"catalog", b"other")):
        with pytest.raises(ValueError):
            script["parse_cases"](invalid)


def test_policy_questions_are_answered_and_real_requests_blocked():
    """提到越权、绕过、密码的合规问题必须进入问答。误拦会让员工得不到答案，还会记入审计。"""
    raw = (Path(__file__).parent / "fixtures/intent_policy.jsonl").read_bytes()
    cases = script["parse_cases"](raw)
    result = script["evaluate"](classify_conversational_intent, cases, 1, errors=True)
    assert result["errors"] == []
    assert result["business_blocked"] == 0


@pytest.mark.parametrize(
    "question,topics",
    [
        ("知识库里有哪些文档？", []),
        ("公司有哪些制度", []),
        ("麻烦展示一下我能访问的资料目录。", []),
        ("有哪些采购制度", ["采购"]),
        ("关于差旅的文件有哪些", ["差旅"]),
        ("会议制度有哪些", ["会议"]),
        ("人事和财务的制度有哪些", ["人事", "财务"]),
    ],
)
def test_catalog_topics(question, topics):
    assert classify_conversational_intent(question) == "catalog"
    assert catalog_topics(question) == topics

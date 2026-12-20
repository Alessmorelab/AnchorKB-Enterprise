"""适用范围与已审核表格行的回归测试。"""

from types import SimpleNamespace as Row
from app.retrieval.evidence import general_policy, approved_rows


def test_general_policy_requires_explicit_applicability():
    question = "员工出差的住宿标准是多少？"
    ranked = [
        Row(document_id=1, document_name="差旅费", content="新员工出差标准"),
        Row(document_id=2, document_name="通用差旅制度", content="员工出差住宿标准"),
    ]
    heads = {1: "专项制度", 2: "适用范围：全体员工"}
    assert general_policy(question, ranked, heads) == 2
    assert general_policy(question, ranked, {}) is None
    for prefix in ("2026 年", "P8", "飞云集团", "飞云科技"):
        assert (
            general_policy(prefix + question, ranked, heads, "飞云科技·知识库") is None
        )


def test_published_rows_exclude_pending_values_and_mixed_text():
    content = "| 温度 | **5°C – 35°C** |\n| 海拔 | 1000m |\n| 未知 | 42 |\n| 温度 | 5°C – 35°C | 1000m |"
    facts = [
        Row(subject="温度", target="5°C – 35°C", state="active"),
        Row(subject="海拔", target="1000m", state="pending"),
    ]
    assert list(approved_rows(content, facts)) == ["| 温度 | **5°C – 35°C** |"]
    facts.append(Row(subject="温度", target="另一个温度", state="archived"))
    assert not list(approved_rows(content, facts))

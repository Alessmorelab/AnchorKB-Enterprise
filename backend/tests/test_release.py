"""监控、证据与审核策略的回归测试，禁止访问模型服务。"""

from types import SimpleNamespace
import pytest
from sqlalchemy.dialects import postgresql

from app.llm.answer_verifier import split_claims
from app.services.benchmark import coverage, aggregate
from app.services.knowledge import visible
from app.workflows.nodes.generate import Draft, Statement, render_draft
from app.llm.prompts import REFUSAL_ANSWER


@pytest.mark.parametrize(
    "line",
    [
        "**会议室可以预约十天**",
        "|类型|上限|\n|---|---|\n|会议室|十天|",
        "## 可以无限次延期",
    ],
)
def test_uncited_facts_never_skipped(line):
    with pytest.raises(ValueError):
        split_claims(
            line + "\n设备可借七天[1]。", [SimpleNamespace(content="设备可借七天")]
        )


def test_structured_citations_and_refusal():
    d = Draft(statements=[Statement(text="甲。乙", sources=[1, 1])])
    assert render_draft(d, 1) == "甲[1]。\n\n乙[1]。"
    with pytest.raises(ValueError):
        render_draft(d, 0)
    assert render_draft(Draft(statements=[]), 1) == REFUSAL_ANSWER
    assert (
        render_draft(
            Draft(
                statements=[Statement(text="根据现有资料，无法确定该数值", sources=[1])]
            ),
            1,
        )
        == REFUSAL_ANSWER
    )


def test_graph_correlates_only_to_chunk():
    sql = str(visible(["finance"]).compile(dialect=postgresql.dialect()))
    assert "NOT (EXISTS" in sql and "knowledge_facts.state !=" in sql
    assert "documents.library_id" in sql and "permission_tags &&" in sql


def test_keyword_coverage_is_not_filename_recall():
    case = SimpleNamespace(
        should_refuse=False,
        expected_keywords=["2,000", "补贴", "500"],
        expected_document_names=["a"],
    )
    chunks = [
        SimpleNamespace(document_name="a", content="补贴 2000 元，1500元"),
        SimpleNamespace(document_name="b", content="500"),
    ]
    assert coverage(chunks, case) == pytest.approx(2 / 3)
    assert coverage([], case) == 0
    assert aggregate([])["recall"] is None


def test_compound_abstention_not_counted_as_positive():
    draft = Draft(
        statements=[Statement(text="片段中未提供确切金额，仅给了预算区间", sources=[1])]
    )
    assert render_draft(draft, 1) == REFUSAL_ANSWER


def test_password_byte_limit():
    from pydantic import ValidationError
    from app.api.schemas.users import UserUpdate

    with pytest.raises(ValidationError):
        UserUpdate(password="短" * 26)
    with pytest.raises(ValidationError):
        UserUpdate(password="short")
    assert UserUpdate(password=None).password is None

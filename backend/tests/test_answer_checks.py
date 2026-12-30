"""数值独立重算与适用范围核对。"""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.calc import safe_calculate
from app.core.scope import base_id
from app.db.models import Alias
from app.llm import answer_verifier, scope_check
from app.llm.answer_verifier import AnswerVerifier
from app.llm.numbers import (
    chinese_number,
    derived_numbers,
    evaluate,
    mentions,
    unmatched_numbers,
)
from app.llm.answer_verifier import _denial_issues, split_claims
from app.llm.scope_check import Scope, mentioned, organization, scope_issues
from app.retrieval.vector_retriever import RetrievedChunk
from tests.conftest import needs_db
from tests.test_documents_db import add_document

POLICY = "奖金按项目利润的 30% 计提，其中 60% 当年发放，40% 次年发放。"


def chunk(content, name="奖金办法.md"):
    return RetrievedChunk(
        chunk_id=uuid4(), document_id=uuid4(), document_name=name, content=content,
        page_no=None, section_path=None, score=0.9, vector_score=0.9,
    )  # fmt: skip


def scope(keyword, kind="机构", applies=True, disclosed=False):
    return Scope(keyword=keyword, kind=kind, applies=applies, disclosed=disclosed)


def scripted(monkeypatch, **outputs):
    calls = []

    def with_structured_output(schema, **_):
        async def ainvoke(messages):
            calls.append((schema.__name__, messages[-1][1]))
            value = outputs[schema.__name__]
            if isinstance(value, list):
                value = value.pop(0)
            if isinstance(value, Exception):
                raise value
            return schema.model_validate(value)

        return SimpleNamespace(ainvoke=ainvoke)

    model = SimpleNamespace(with_structured_output=with_structured_output)
    monkeypatch.setattr(answer_verifier, "get_chat_model", lambda: model)
    return calls


def report(*scopes, count=1):
    checks = [dict(index=i + 1, supported=True, reason="") for i in range(count)]
    return dict(checks=checks, missing=[], scopes=[s.model_dump() for s in scopes])


def test_calculator_keeps_function_arguments_apart():
    assert safe_calculate("min(900 * 10%, 70)")[1] == 70
    assert safe_calculate("max(1200，5)")[1] == 1200
    assert safe_calculate("1,280 / 4")[1] == 320


def test_numbers_already_in_sources_are_not_recalculated():
    known = "提前三十日，最长不超过六个月，十二个月内有效，比例 80%，金额 2,400 万元"
    answer = (
        "提前 30 日[1]，12 个月，P8 与 v3.1，80%，2,400 万元即 24,000,000 元，2026 年。"
    )
    assert derived_numbers(answer, known) == {}
    assert [chinese_number(n) for n in ("十五", "二十", "一千二百", "三万五千")] == [
        15, 20, 1200, 35000,
    ]  # fmt: skip
    # 80% 不能当成已经给出了 8,000
    assert list(derived_numbers("共 8,000 元", known)) == ["8,000"]


@pytest.mark.parametrize(
    "answer, expression, ok",
    [
        ("每年 570 万元", "24000000 * 23.75%", True),
        ("上升 0.40 个百分点", "23.0% - 22.6%", True),
        ("共 106,666.67 元", "1280000 / 12", True),
        ("约 107,000 元", "1280000 / 12", True),
        ("共 107,000 元", "1280000 / 12", False),
        ("共 1,600 股", "10000 * 20% = 2000 股", False),
    ],
)
def test_derived_numbers_match_by_displayed_precision(answer, expression, ok):
    wrong = unmatched_numbers(answer, derived_numbers(answer, ""), evaluate(expression))
    assert (wrong == []) is ok


def test_discount_and_rounding_of_source_numbers_are_not_new_numbers():
    known = "报价 7 折，另一档八五折，营收 2,340.10 万元"
    assert derived_numbers("按 70%、85% 计，营收 2,340 万元", known) == {}
    assert list(derived_numbers("按 75% 计，营收 2,341 万元", known)) == ["75", "2,341"]


def test_percentage_is_not_mistaken_for_the_amount():
    assert mentions("共 8,000 元", 8000) and mentions("共 0.8 万元", 8000)
    assert not mentions("归属比例为 80%", 8000)
    assert mentions("可休十五天", 15)


def test_unusable_expression_is_ignored():
    assert evaluate("基数乘以比例") == [] and evaluate("1 / 0") == []


@pytest.mark.asyncio
async def test_wrong_base_is_rejected_even_when_every_sentence_has_a_source(
    monkeypatch,
):
    steps = [
        dict(meaning="当年发放", expression="500000 * 30% * 60%", asked=True),
        dict(meaning="次年发放", expression="500000 * 30% * 40%", asked=True),
    ]
    question = "利润 500,000 元，当年和次年各发多少？"
    calls = scripted(
        monkeypatch, Report=report(count=2), Recalculation=dict(steps=steps)
    )

    async def verify(text):
        return await AnswerVerifier().verify(question, text, [chunk(POLICY)])

    wrong = await verify("当年发放 90,000 元[1]。次年发放 36,000 元[1]。")
    assert not wrong.verified
    assert "36,000" in wrong.reason and "60,000" in wrong.reason
    # 重算时看不到候选回答，否则会跟着错
    seen = next(text for name, text in calls if name == "Recalculation")
    assert "36,000" not in seen and "90,000" not in seen
    assert (await verify("当年发放 90,000 元[1]。次年发放 60,000 元[1]。")).verified
    # 算式的中间值可以写进回答，但不能顶替问题要的数值
    full = "总额 150,000 元，当年发放 90,000 元[1]。次年发放 60,000 元[1]。"
    assert (await verify(full)).verified
    swapped = await verify("当年发放 150,000 元[1]。次年发放 60,000 元[1]。")
    assert not swapped.verified and "当年发放缺失或有误" in swapped.reason


@pytest.mark.asyncio
async def test_constants_in_the_expression_are_not_unexplained_numbers(monkeypatch):
    """年费除以 12 个月：12 不在原文里，但独立算式同样用到了它。"""
    steps = [dict(meaning="每月费用", expression="60000 / 12", asked=True)]
    text = "每月 5,000 元（60,000 ÷ 12 个月）[1]。"
    calls = scripted(
        monkeypatch,
        Report=dict(report(), missing=["无"]),
        # 第一次没有列出算式，不能因此否定回答
        Recalculation=[dict(steps=[]), dict(steps=steps)],
    )
    source = [chunk("年费 60,000 元。")]
    assert (await AnswerVerifier().verify("每月多少钱", text, source)).verified
    assert [name for name, _ in calls].count("Recalculation") == 2


@pytest.mark.asyncio
async def test_retry_tells_the_model_which_checks_are_absent(monkeypatch):
    calls = scripted(monkeypatch, Report=[report(count=1), report(count=2)])
    text = "按 30% 计提[1]。60% 当年发放[1]。"
    assert (await AnswerVerifier().verify("怎么发", text, [chunk(POLICY)])).verified
    assert len(calls) == 2 and "index 1 至 2" in calls[1][1]


@pytest.mark.asyncio
async def test_no_extra_call_without_calculated_numbers(monkeypatch):
    calls = scripted(monkeypatch, Report=report())
    result = await AnswerVerifier().verify(
        "比例多少", "按 30% 计提[1]。", [chunk(POLICY)]
    )
    assert result.verified and [name for name, _ in calls] == ["Report"]


@pytest.mark.asyncio
async def test_rule_for_one_group_is_not_reused_for_another(monkeypatch):
    library = "云帆科技在武汉设有办事处。云帆科技工服管理办法 2026-01-01 生效。"

    async def mentioned(words, *_):
        return any(w in library for w in words)

    async def organization():
        return "云帆科技"

    monkeypatch.setattr(scope_check, "mentioned", mentioned)
    monkeypatch.setattr(scope_check, "organization", organization)
    chunks = [chunk("员工每年可领取一次工服。")]

    async def issues(question, *scopes, answer="每年一次[1]。"):
        return await scope_issues(question, answer, list(scopes), chunks, None)

    # 模型说适用，但整个知识库都没有这个机构；不能因为含有本公司名称就算提到过
    asked = "云帆科技苏黎世研发中心的员工几年发工服"
    found = await issues(asked, scope("云帆科技苏黎世研发中心"))
    assert "苏黎世" in found[0]
    assert await issues("武汉办事处员工几年发工服", scope("武汉办事处")) == []
    assert await issues("实习生几年发工服", scope("实习生", "人员类别", False))
    assert await issues("按 2019 版几年发一次", scope("2019 版", "制度版本"))
    assert await issues("按 2026 版几年发一次", scope("2026 版", "制度版本")) == []
    # 去陌生城市出差仍可能适用“其他城市”一类的规定
    assert await issues("去苏黎世出差", scope("苏黎世", "其他")) == []
    assert await issues("大客户怎么领", scope("大客户", "其他", False)) == []
    # 是不是机构看问题原文：模型归入“其他”或漏列时，仍要查有没有这家机构
    asked_unit = "旗下医疗子公司“云帆医联”的员工几年发工服"
    assert await issues(asked_unit, scope("云帆医联", "其他", False))
    assert await issues(asked_unit)
    assert await issues("苏黎世研发中心几年发工服", scope("苏黎世", "其他"))
    assert await issues("武汉办事处几年发工服", scope("武汉", "其他", False)) == []
    assert await issues("制度里的“工服”几年发一次") == []
    # 如实说明没有相关资料即可；只由模型声称已说明则不算
    honest = "资料没有提到苏黎世研发中心的工服规定[1]。"
    assert await issues(asked, scope("苏黎世研发中心"), answer=honest) == []
    assert await issues(asked, scope("苏黎世研发中心", disclosed=True))
    # 模型虚构的限定、本公司名称和泛称不参与判断
    assert await issues("几年发工服", scope("苏黎世")) == []
    assert await issues("我们公司几年发工服", scope("我们公司", applies=False)) == []
    assert await issues("云帆科技几年发工服", scope("云帆科技", applies=False)) == []


@pytest.mark.parametrize(
    "answer,rejected",
    [
        ("公司没有设立托育补贴[1]。", True),
        ("根据提供的资料，公司没有关于托育补贴的规定[1]。", True),
        ("资料中没有提到托育补贴[1]。", False),
        # 原文谈到这件事时，由逐句核验判断对错
        ("公司没有提供夜班补贴[1]。", False),
        ("客户未提供书面确认的，申请作废[1]。", False),
    ],
)
def test_silence_is_not_a_denial(answer, rejected):
    source = chunk("夜班补贴自本年起取消。客户须附书面确认，否则申请作废。")
    assert bool(_denial_issues(split_claims(answer, [source]))) is rejected


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "keyword,kind",
    [
        ("远航技术部", "部门"),
        ("北辰子公司", "子公司"),
        ("清河办事处", "分支机构"),
        ("南岭分公司", "分支"),
    ],
)
async def test_unknown_organization_cannot_borrow_another_policy(
    monkeypatch, keyword, kind
):
    async def organization():
        return "星云集团"

    async def absent(words, permissions):
        assert keyword in words and permissions == ["员工"]
        return False

    monkeypatch.setattr(scope_check, "organization", organization)
    monkeypatch.setattr(scope_check, "mentioned", absent)
    evidence = [chunk("总部员工借用设备需要主管批准。", "设备借用.md")]

    async def issues(answer, disclosed=True):
        return await scope_issues(
            f"{keyword}借用设备需要谁批准？",
            answer,
            [scope(keyword, kind, applies=True, disclosed=disclosed)],
            evidence,
            ["员工"],
        )

    gap = f"资料没有提到{keyword}的借用规定[1]"
    rule = "仍应按总部规定由主管批准[1]"
    assert await issues(f"{gap}。{rule}。")
    assert await issues(f"{rule}。{gap}。", disclosed=False)
    assert await issues(f"{gap}；{rule}。")
    assert await issues(f"{gap}，{rule}。")
    assert await issues(f"{rule}。")
    assert not await issues(f"{gap}。因此无法确定审批人。[1]")
    assert not await issues(f"对于{keyword}，目前未找到相关规定[1]。", disclosed=False)


@needs_db
@pytest.mark.asyncio
async def test_library_lookup_respects_permissions_and_aliases(db, monkeypatch):
    monkeypatch.setattr(scope_check, "AsyncSessionLocal", db)
    first = await add_document(db, "a.md", contents=["在 武汉 设有办事处"])
    await add_document(
        db, "b.md", contents=["拟设立拉萨办事处"], permission_tags=["board"]
    )
    async with db() as session:
        session.add(Alias(library_id=base_id.get(), alias="江城", canonical="武汉"))
        await session.commit()
    assert await mentioned({"武汉设有"}, ["public"])
    assert await mentioned({"江城"}, ["public"])
    assert not await mentioned({"江城医疗"}, ["public"])
    assert not await mentioned({"拉萨"}, ["public"])
    assert await mentioned({"苏黎世", "拉萨"}, ["board"])
    assert not await mentioned({"拉萨"}, None, {first.id})
    assert (await organization()).startswith("test-")

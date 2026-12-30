"""一段原文里只有一条说法失效时，只隔离那一句。"""

from types import SimpleNamespace

from app.services.outdated import split_outdated

TABLE = """## 二、维护团队
| 系统 | 维护团队 | 负责人 |
| --- | --- | --- |
| 潮汐网关 | 云杉团队 | 甲 |
| 订单中心 | 青松团队 | 乙 |
| 报表平台 | 云杉团队 | 丙 |

说明：潮汐网关由云杉团队维护，负责人为甲；订单中心由青松团队维护。"""


def fact(subject, target, state="active"):
    return SimpleNamespace(subject=subject, target=target, state=state)


def test_only_the_replaced_row_and_clause_are_held():
    facts = [
        fact("潮汐网关", "云杉团队", "archived"),
        fact("订单中心", "青松团队"),
        fact("报表平台", "云杉团队"),
    ]
    kept, held = split_outdated(TABLE, facts)
    assert kept == """## 二、维护团队
| 系统 | 维护团队 | 负责人 |
| --- | --- | --- |
| 订单中心 | 青松团队 | 乙 |
| 报表平台 | 云杉团队 | 丙 |

订单中心由青松团队维护。"""
    assert held == """## 二、维护团队
| 系统 | 维护团队 | 负责人 |
| --- | --- | --- |
| 潮汐网关 | 云杉团队 | 甲 |
说明：潮汐网关由云杉团队维护，负责人为甲；"""


def test_unconfirmed_mentions_of_the_old_value_are_held_too():
    # 没有已发布事实说明报表平台归云杉团队，宁可一起隔离
    kept, held = split_outdated(TABLE, [fact("潮汐网关", "云杉团队", "archived")])
    assert "云杉" not in kept and "报表平台" in held
    text = "潮汐网关由云杉团队维护。值班请找云杉同学。机房在三楼。"
    assert split_outdated(text, [fact("潮汐网关", "云杉团队", "rejected")]) == (
        "机房在三楼。",
        "潮汐网关由云杉团队维护。值班请找云杉同学。",
    )


def test_sentences_that_lean_on_the_old_one_go_with_it():
    text = "年假上限为 5 天。其中未休完的可顺延。病假按 15 天计。"
    assert split_outdated(text, [fact("年假", "5 天", "archived")]) == (
        "病假按 15 天计。",
        "年假上限为 5 天。其中未休完的可顺延。",
    )


def test_spreadsheet_records_are_never_cut_in_half():
    text = "系统：潮汐网关；团队：云杉团队；电话：8100\n系统：订单中心；团队：青松团队；电话：8200"
    kept, held = split_outdated(text, [fact("潮汐网关", "云杉团队", "archived")])
    assert held == "系统：潮汐网关；团队：云杉团队；电话：8100"
    assert kept == "系统：订单中心；团队：青松团队；电话：8200"


def test_whole_passage_stays_held_when_unsure():
    stale = [fact("潮汐网关", "云杉团队", "archived")]
    # 原文换了说法，找不到是哪一句
    assert split_outdated("网关交给信息部的老师傅照看。机房在三楼。", stale) is None
    # 整段只说了这一件事
    assert split_outdated("## 维护\n潮汐网关由云杉团队维护。", stale) is None
    # 小标题就是失效的说法，下面的内容都可能与它有关
    assert split_outdated("## 云杉团队\n机房在三楼。", stale) is None
    assert split_outdated(TABLE, [fact("潮汐网关", "云杉团队", "pending")]) is None

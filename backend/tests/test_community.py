"""知识社区：每个社区的中心实体必须属于它自己，日期和金额不能把无关的内容连起来。"""

import pytest

from app.services import community


@pytest.mark.asyncio
async def test_hub_belongs_to_its_own_community(monkeypatch):
    left = [("信息部", "管理", f"系统{i}") for i in range(5)]
    right = [("采购制度", r, f"条款{i}") for i in range(2) for r in ("规定", "适用")]
    # 跨社区的边：主语属于采购社区，宾语是度数更高的信息部
    edges = [
        (s, r, t, "a.md", "c") for s, r, t in [*left, *right, ("采购制度", "支持", "信息部")]
    ]

    async def visible(*_args, **_kwargs):
        return edges

    monkeypatch.setattr(community, "_load_visible_edges", visible)
    found = await community.build_communities(None, None)
    membership = community._detect_communities(edges)

    assert {c["hub"] for c in found} == {"信息部", "采购制度"}
    assert all(membership[c["hub"]] == c["id"] for c in found)
    assert sum(c["node_count"] for c in found) == len(membership)


@pytest.mark.parametrize(
    "name",
    ["2026-01-01", "2018年12月29日", "12 个月", "19.00%", "8110", "满 36 个月", "1,280,000 元/年起",
     "48 小时内", "≤ 21.6 分钟", "3,000ms", "200 MB", "十五日内", "三分之二", "15s", "08:30～10:00"],
)
def test_dates_amounts_and_durations_are_values(name):
    assert community.is_value(name)


@pytest.mark.parametrize(
    "name",
    ["用人单位", "星穹 API 网关", "P0 级故障", "ERR_GW_4013", "2026 年信息安全培训", "三方协议",
     "L3 高危变更", "P7", "AES-256", "TLS 1.3", "3 年固定期限合同", "人力资源部", "一级部门", "万象平台"],
)
def test_names_with_numbers_are_still_entities(name):
    assert not community.is_value(name)


@pytest.mark.asyncio
async def test_shared_date_does_not_connect_unrelated_documents(monkeypatch):
    edges = [
        ("报销制度", "生效时间", "2026-01-01", "a.md", "c1", "d1"),
        ("报销制度", "由谁审批", "财务中心", "a.md", "c1", "d1"),
        ("值班手册", "生效时间", "2026-01-01", "b.md", "c2", "d2"),
        ("值班手册", "由谁审批", "运维中心", "b.md", "c2", "d2"),
    ]

    async def visible(*_args, **_kwargs):
        return edges

    monkeypatch.setattr(community, "_load_visible_edges", visible)
    path = lambda a, b: community.find_shortest_path(None, None, source=a, target=b)  # noqa: E731
    assert not (await path("报销制度", "值班手册"))["found"]
    [step] = (await path("财务中心", "报销制度"))["steps"]
    assert (step["chunk_id"], step["document_id"]) == ("c1", "d1")
    # 直接问某个日期仍然能查到
    assert (await path("报销制度", "2026-01-01"))["found"]

    found = await community.build_communities(None, None)
    assert {c["hub"] for c in found} & {"2026-01-01"} == set()
    assert len(found) == 2
    around = await community.build_subgraph(None, None, center="报销制度")
    assert {n["id"]: n["value"] for n in around["nodes"]} == {
        "报销制度": False,
        "2026-01-01": True,
        "财务中心": False,
    }

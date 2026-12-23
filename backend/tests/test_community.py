"""知识社区：每个社区的中心实体必须属于它自己。"""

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

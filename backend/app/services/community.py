"""GraphRAG 知识社区发现、最短路径追踪与交互子图构建（全链路遵循 RBAC 可见性）。"""

from __future__ import annotations

import re
from collections import Counter, defaultdict, deque
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KnowledgeFact as Fact
from app.services.knowledge import visible


_UNITS = r"\s\d.,，:：/\-–—~～≤≥<>%％()（）+年月日天周时分秒个工作小钟自然元万亿份件次轮人家台局倍至及满前后内每起约以上下含"
_VALUE = re.compile(
    rf"(?=.*\d)[{_UNITS}]+(?:m?s|[KMGT]?B|DPI)?[{_UNITS}]*", re.I
)
_SPELLED = re.compile(
    r"[一二三四五六七八九十百千万两半]+个?(?:年|月|日|天|小时|工作日|分之[一二三四五六七八九十]+)"
    r"(?:以?内|以上|以下|前|后)?"
)


def is_value(name: str) -> bool:
    """日期、金额、时长这类取值。它们描述某个实体，本身不是实体，也不能把两个实体连在一起。"""
    text = name.strip()
    return bool(_VALUE.fullmatch(text) or _SPELLED.fullmatch(text))


# 主语、关系、宾语、文档名、片段编号、文档编号
Edge = tuple[str, ...]


async def _load_visible_edges(
    session: AsyncSession,
    permissions: list[str] | None,
    *,
    relation: str | None = None,
    limit: int = 4000,
) -> list[Edge]:
    """按 (主语, 关系, 宾语) 去重后的授权关系。"""
    stmt = (
        visible(permissions)
        .where(Fact.relation != "摘录")
        .with_only_columns(
            Fact.subject,
            Fact.relation,
            Fact.target,
            Fact.chunk_id,
            maintain_column_froms=True,
        )
    )
    if relation and relation.strip():
        stmt = stmt.where(Fact.relation == relation.strip())
    # 直接取 (Fact, DocumentChunk, Document) 以便携带文档名
    full_stmt = visible(permissions).where(Fact.relation != "摘录")
    if relation and relation.strip():
        full_stmt = full_stmt.where(Fact.relation == relation.strip())
    rows = (await session.execute(full_stmt.limit(limit))).all()
    edges: list[Edge] = []
    seen: set[tuple[str, str, str]] = set()
    for f, c, d in rows:
        key = (f.subject, f.relation, f.target)
        if key in seen:
            continue
        seen.add(key)
        edges.append(
            (f.subject, f.relation, f.target, d.name, str(c.id), str(d.id))
        )
    return edges


def _detect_communities(
    edges: list[Edge],
) -> dict[str, int]:
    """轻量确定性标签传播社区发现（Label Propagation），按度数打破平局。"""
    adj: dict[str, Counter[str]] = defaultdict(Counter)
    degree: Counter[str] = Counter()
    owner: dict[str, str] = {}
    for s, _, t, *_ in edges:
        if s == t:
            continue
        # 同一个日期或金额出现在两份文档里不代表它们有关，不参与分组，只跟着所属的实体着色
        if is_value(t) and not is_value(s):
            owner.setdefault(t, s)
            adj.setdefault(s, Counter())
            continue
        adj[s][t] += 1
        adj[t][s] += 1
        degree[s] += 1
        degree[t] += 1

    nodes = sorted(adj.keys(), key=lambda n: (-degree[n], n))
    labels = {n: idx for idx, n in enumerate(nodes)}

    for _ in range(6):
        changed = False
        for node in nodes:
            counts: Counter[int] = Counter()
            for nb, w in adj[node].items():
                counts[labels[nb]] += w
            if not counts:
                continue
            best_label = min(counts.keys(), key=lambda lbl: (-counts[lbl], lbl))
            if best_label != labels[node]:
                labels[node] = best_label
                changed = True
        if not changed:
            break

    # 按社区规模重编号为 0, 1, 2...
    groups: dict[int, list[str]] = defaultdict(list)
    for n, lbl in labels.items():
        groups[lbl].append(n)
    ordered_labels = sorted(
        groups.keys(),
        key=lambda lbl: (-len(groups[lbl]), -max(degree[n] for n in groups[lbl]), lbl),
    )
    remap = {old: new for new, old in enumerate(ordered_labels)}
    found = {n: remap[lbl] for n, lbl in labels.items()}
    for value, entity in owner.items():
        found.setdefault(value, found[entity])
    return found


async def build_communities(
    session: AsyncSession,
    permissions: list[str] | None,
    *,
    max_communities: int = 12,
) -> list[dict[str, Any]]:
    """聚合授权图谱的 Top 知识社区及其代表实体、来源文档和关键关系摘要。"""
    edges = await _load_visible_edges(session, permissions)
    if not edges:
        return []

    node_comm = _detect_communities(edges)
    degree: Counter[str] = Counter()
    comm_nodes: dict[int, set[str]] = defaultdict(set)
    comm_edges: dict[int, list[Edge]] = defaultdict(list)
    comm_docs: dict[int, Counter[str]] = defaultdict(Counter)

    for e in edges:
        s, _, t, doc_name, *_ = e
        degree[s] += 1
        degree[t] += 1
        cid = node_comm.get(s, 0)
        comm_nodes[cid].add(s)
        comm_nodes[cid].add(t)
        comm_edges[cid].append(e)
        comm_docs[cid][doc_name] += 1

    ranked_cids = sorted(
        comm_nodes.keys(),
        key=lambda cid: (-len(comm_edges[cid]), -len(comm_nodes[cid]), cid),
    )[:max_communities]

    communities: list[dict[str, Any]] = []
    for cid in ranked_cids:
        members = sorted(
            comm_nodes[cid], key=lambda n: (is_value(n), -degree[n], n)
        )
        # 跨社区的边会把对方的节点带进来，中心只能从本社区的节点里选
        own = [n for n in members if node_comm.get(n) == cid] or members
        hub = own[0]
        top_docs = [doc for doc, _ in comm_docs[cid].most_common(5)]
        sample_edges = [
            f"{s} —{r}→ {t}" for s, r, t, *_ in comm_edges[cid][:6]
        ]
        communities.append(
            {
                "id": cid,
                "hub": hub,
                "title": f"{hub} 知识社区",
                "node_count": len(own),
                "edge_count": len(comm_edges[cid]),
                "top_entities": [[n, degree[n]] for n in members[:8] if not is_value(n)],
                "documents": top_docs,
                "sample_edges": sample_edges,
            }
        )
    return communities


async def build_subgraph(
    session: AsyncSession,
    permissions: list[str] | None,
    *,
    center: str = "",
    relation: str | None = None,
    max_nodes: int = 44,
) -> dict[str, Any]:
    """围绕选中实体构建 1~2 跳可交互力导向子图，附带社区编号与度数。"""
    edges = await _load_visible_edges(session, permissions, relation=relation)
    if not edges:
        return {"center": center, "nodes": [], "edges": []}

    node_comm = _detect_communities(edges)
    adj: dict[str, list[Edge]] = defaultdict(list)
    degree: Counter[str] = Counter()
    for e in edges:
        s, _, t, *_ = e
        degree[s] += 1
        degree[t] += 1
        adj[s].append(e)
        if t != s:
            adj[t].append(e)

    if not center or center not in adj:
        center = max(degree.keys(), key=lambda n: (degree[n], n))

    # BFS 收集 1 跳 + 高价值 2 跳节点
    hops: dict[str, int] = {center: 0}
    queue: deque[str] = deque([center])
    while queue and len(hops) < max_nodes:
        cur = queue.popleft()
        cur_hop = hops[cur]
        if cur_hop >= 2 or (cur_hop and is_value(cur)):
            continue
        neighbors = sorted(
            adj[cur],
            key=lambda e: -(degree[e[2] if e[0] == cur else e[0]]),
        )
        cap = 22 if cur_hop == 0 else 5
        added_here = 0
        for s, _, t, *_ in neighbors:
            nb = t if s == cur else s
            if nb in hops:
                continue
            hops[nb] = cur_hop + 1
            queue.append(nb)
            added_here += 1
            if len(hops) >= max_nodes or added_here >= cap:
                break

    sub_nodes = [
        {
            "id": n,
            "degree": degree[n],
            "community": node_comm.get(n, 0),
            "hop": hops[n],
            "value": is_value(n),
        }
        for n in sorted(hops.keys(), key=lambda k: (hops[k], -degree[k], k))
    ]
    sub_edges = [
        {
            "source": s,
            "target": t,
            "relation": r,
            "document_name": doc_name,
            "chunk_id": cid,
        }
        for s, r, t, doc_name, cid, *_ in edges
        if s in hops and t in hops
    ][:120]
    return {"center": center, "nodes": sub_nodes, "edges": sub_edges}


async def find_shortest_path(
    session: AsyncSession,
    permissions: list[str] | None,
    *,
    source: str,
    target: str,
    max_hops: int = 5,
) -> dict[str, Any]:
    """在授权图谱中查找任意两实体间的最短关系路径（无向 BFS）。"""
    src, dst = source.strip(), target.strip()
    if not src or not dst or src == dst:
        return {"found": False, "hops": 0, "nodes": [], "steps": []}

    edges = await _load_visible_edges(session, permissions)
    adj: dict[str, list[tuple[str, Edge]]] = defaultdict(list)
    for e in edges:
        s, _, t, *_ = e
        adj[s].append((t, e))
        adj[t].append((s, e))

    if src not in adj or dst not in adj:
        return {"found": False, "hops": 0, "nodes": [], "steps": []}

    visited: set[str] = {src}
    parent: dict[str, tuple[str, Edge]] = {}
    queue: deque[tuple[str, int]] = deque([(src, 0)])

    while queue:
        cur, dist = queue.popleft()
        if dist >= max_hops or (dist and is_value(cur)):
            continue
        for nb, edge in adj[cur]:
            if nb in visited:
                continue
            visited.add(nb)
            parent[nb] = (cur, edge)
            if nb == dst:
                path_nodes = [dst]
                steps: list[dict[str, str]] = []
                walk = dst
                while walk in parent:
                    prev, (s, r, t, doc_name, cid, *rest) = parent[walk]
                    steps.append(
                        {
                            "from": prev,
                            "to": walk,
                            "subject": s,
                            "relation": r,
                            "target": t,
                            "document_name": doc_name,
                            "chunk_id": cid,
                            "document_id": rest[0] if rest else "",
                        }
                    )
                    path_nodes.append(prev)
                    walk = prev
                path_nodes.reverse()
                steps.reverse()
                return {
                    "found": True,
                    "hops": len(steps),
                    "nodes": path_nodes,
                    "steps": steps,
                }
            queue.append((nb, dist + 1))

    return {"found": False, "hops": 0, "nodes": [], "steps": []}

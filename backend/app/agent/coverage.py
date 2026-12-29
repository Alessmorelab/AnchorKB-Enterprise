"""在固定候选预算内保留不同工具的靠前命中。"""

from app.retrieval.vector_retriever import RetrievedChunk


def reserve_hits(
    ranked: list[RetrievedChunk], groups: list[list[str]], limit: int
) -> list[RetrievedChunk]:
    """仅补回被截断的工具代表，沿用证据池中的合并结果和其余候选的相对顺序。"""
    by_id = {}
    for hit in ranked:
        by_id.setdefault(str(hit.chunk_id), hit)
    top = list(by_id)[: max(0, limit)]
    if len(groups) > 1 and 1 < len(top) < len(by_id):
        heads = [[cid for cid in group[:2] if cid in by_id] for group in groups]
        for head in heads:
            selected = set(top)
            if not head or not selected.isdisjoint(head):
                continue
            # 先检查全部组，避免替换掉尚未遍历到的组的唯一代表。首位始终保留。
            for i in range(len(top) - 1, 0, -1):
                if any(selected.intersection(other) == {top[i]} for other in heads):
                    continue
                top.pop(i)
                top.append(head[0])
                break
    return [by_id[cid] for cid in top]

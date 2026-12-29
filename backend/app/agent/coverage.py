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


def cover_missing_terms(
    ranked: list[RetrievedChunk], question: str, limit: int
) -> list[RetrievedChunk]:
    """若多问的某一主题被相似片段挤出，给能补足原问实词的正文留一个位置。"""
    from app.ingestion.local import terms
    from app.retrieval.generic import TITLE_WORDS

    if limit < 2 or len(ranked) <= limit:
        return ranked
    keys = {t for t in terms(question) - TITLE_WORDS if len(t) >= 2 and not t.isdigit()}
    missing = keys.difference(*(terms(c.content) for c in ranked[:limit]))
    if len(missing) < 3:
        return ranked

    def gain(c):
        hits = terms(c.content) & keys
        return len(hits & missing), len(hits)

    best = max(ranked[limit:], key=gain)
    novel, total = gain(best)
    # 要求有多处字面依据，且候选本来就与其他问句条件有关。首位和其余相对顺序不变。
    if novel < 3 or total <= novel:
        return ranked
    index = ranked.index(best, limit)
    return [
        *ranked[: limit - 1],
        best,
        *ranked[limit - 1 : index],
        *ranked[index + 1 :],
    ]

"""以可见实体为起点，双向扩展两跳，返回关系路径上的原始证据。"""

from sqlalchemy import func, or_

from app.db.models import KnowledgeFact as Fact
from app.ingestion.local import terms
from app.retrieval.vector_retriever import RetrievedChunk
from app.services.knowledge import visible


def label(f):
    return f"{f.subject} —{f.relation}→ {f.target}"


_GENERIC_HUB_TOKENS = {
    "什么", "多少", "怎么", "如何", "哪些", "哪个", "是否", "可以", "需要", "分别",
    "以及", "同时", "如果", "公司", "企业", "星图", "图数", "数科", "客户", "员工",
    "系统", "管理", "制度", "规范", "规定", "办法",
}


class GraphRetriever:
    def __init__(self, session):
        self.session = session

    async def search(self, query, top_k, *, permission_tags):
        query = query.strip().casefold()
        if not query:
            return []
        from app.db.models import Alias
        from app.core.scope import base_id
        from sqlalchemy import select

        aliases = dict(
            (
                await self.session.execute(
                    select(Alias.alias, Alias.canonical).where(
                        Alias.library_id == base_id.get()
                    )
                )
            ).all()
        )
        for alias, canonical in aliases.items():
            if alias.casefold() in query or canonical.casefold() in query:
                query += " " + alias.casefold() + " " + canonical.casefold()
        stmt = visible(permission_tags)

        def match(col):
            return (func.length(col) >= 2) & (func.strpos(query, func.lower(col)) > 0)

        direct = or_(match(Fact.subject), match(Fact.target))
        # 先扩大候选池并优先长/具体实体，防止「星图数科/客户」等大节点按 Fact.id 截断挤掉真正相关的边
        seeds = (
            await self.session.execute(
                stmt.where(or_(direct, Fact.summary.icontains(query, autoescape=True)))
                .order_by(
                    direct.desc(),
                    (Fact.relation != "摘录").desc(),
                    func.length(Fact.subject).desc(),
                    Fact.id,
                )
                .limit(max(top_k * 20, 160))
            )
        ).all()
        if not seeds:
            return []
        raw_tokens = terms(query)
        specific_tokens = raw_tokens - _GENERIC_HUB_TOKENS or raw_tokens

        def relevance(f, chunk_content: str = ""):
            fact_tokens = terms(
                f.subject + " " + f.relation + " " + f.target + " " + f.summary
            )
            spec_hits = len(specific_tokens & fact_tokens)
            body_hits = len(specific_tokens & terms(chunk_content)) if chunk_content else 0
            return spec_hits * 3 + min(body_hits, 4)

        scored_seeds = [
            (relevance(row[0], row[1].content), row) for row in seeds
        ]
        # 剔除仅靠「星图数科/客户」等大实体撞上、与问句核心词零重合的噪声边
        scored_seeds = [(s, row) for s, row in scored_seeds if s >= 3]
        if not scored_seeds:
            return []
        scored_seeds.sort(key=lambda item: item[0], reverse=True)
        seeds = [row for _, row in scored_seeds[: top_k * 4]]

        links = {}
        paths = []
        for row in seeds:
            f = row[0]
            paths.append((relevance(f, row[1].content), [row]))
            if f.relation == "摘录":
                continue
            for a, b in ((f.subject, f.target), (f.target, f.subject)):
                if len(a) >= 2 and a.casefold() in query and len(b) >= 2:
                    links.setdefault(b, row)
        if links:
            for alias, canonical in aliases.items():
                if alias in links:
                    links.setdefault(canonical, links[alias])
                if canonical in links:
                    links.setdefault(alias, links[canonical])
            neighbors = stmt.where(
                or_(Fact.subject.in_(links), Fact.target.in_(links)),
                Fact.relation != "摘录",
            )
            for row in await self.session.execute(
                neighbors.order_by(Fact.id).limit(top_k * 12)
            ):
                f = row[0]
                for node in (f.subject, f.target):
                    if node not in links:
                        continue
                    first = links[node]
                    if first[0].id == f.id:
                        continue
                    # 用问题中尚未覆盖的具体词挑选第二跳
                    extra = (specific_tokens - terms(node)) & terms(
                        f.relation + " " + f.subject + " " + f.target + " " + f.summary
                    )
                    if not extra:
                        continue
                    paths.append(
                        (relevance(first[0], first[1].content) + len(extra) * 3, [first, row])
                    )
        hits = {}
        for _, path in sorted(paths, key=lambda p: p[0], reverse=True):
            route = "  ·  ".join(label(row[0]) for row in path)
            for f, c, d in path:
                if c.id in hits:
                    continue
                hits[c.id] = RetrievedChunk(
                    chunk_id=c.id,
                    document_id=d.id,
                    document_name=d.name,
                    content=c.content,
                    page_no=c.page_no,
                    section_path=c.section_path,
                    score=0,
                    sources=("wiki",) if f.relation == "摘录" else ("graph", "wiki"),
                    graph_path=route if f.relation != "摘录" else None,
                    wiki_topic=f.subject,
                    wiki_summary=f.summary,
                    graph_hops=len(path),
                )
        return list(hits.values())[:top_k]

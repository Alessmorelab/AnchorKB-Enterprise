"""以可见实体为起点，双向扩展两跳，返回关系路径上的原始证据。"""

from sqlalchemy import func, or_

from app.db.models import KnowledgeFact as Fact
from app.ingestion.local import terms
from app.retrieval.vector_retriever import RetrievedChunk
from app.services.knowledge import visible


def label(f):
    return f"{f.subject} —{f.relation}→ {f.target}"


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
        # Wiki 摘要与实体可以命中不同的片段。摘要只做召回提示，答案仍引用原文。
        seeds = (
            await self.session.execute(
                stmt.where(or_(direct, Fact.summary.icontains(query, autoescape=True)))
                .order_by(direct.desc(), Fact.id)
                .limit(top_k * 4)
            )
        ).all()
        if not seeds:
            return []
        tokens = terms(query)

        def relevance(f):
            return len(
                tokens
                & terms(f.subject + " " + f.relation + " " + f.target + " " + f.summary)
            )

        seeds.sort(key=lambda row: relevance(row[0]), reverse=True)
        links = {}
        paths = []
        for row in seeds:
            f = row[0]
            paths.append((relevance(f), [row]))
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
                neighbors.order_by(Fact.id).limit(top_k * 10)
            ):
                f = row[0]
                for node in (f.subject, f.target):
                    if node not in links:
                        continue
                    first = links[node]
                    if first[0].id == f.id:
                        continue
                    # 用问题中尚未覆盖的关系或实体挑选第二跳。
                    extra = (tokens - terms(node)) & terms(
                        f.relation + " " + f.subject + " " + f.target + " " + f.summary
                    )
                    if not extra:
                        continue
                    paths.append((relevance(first[0]) + len(extra), [first, row]))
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

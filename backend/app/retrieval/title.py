"""文件名和段落标题单独参与融合，按命中词数量排序。"""

from sqlalchemy import select, func, case, or_
from app.db.models import Document, DocumentChunk
from app.db.repositories.chunk_repo import _permission_where, _published
from app.ingestion.local import terms
from app.retrieval.vector_retriever import RetrievedChunk


class TitleRetriever:
    def __init__(self, session):
        self.session = session

    async def search(self, query, top_k, *, permission_tags):
        tokens = sorted(terms(query), key=lambda s: (-len(s), s))[:24]
        if not tokens:
            return []
        title = func.lower(func.concat(Document.name, " ", DocumentChunk.section_path))
        tests = [func.strpos(title, word) > 0 for word in tokens]
        score = sum(case((test, 1), else_=0) for test in tests)
        stmt = (
            select(DocumentChunk, Document.name, score)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Document.status == "ready",
                _permission_where(permission_tags),
                _published(),
                or_(*tests),
            )
            .order_by(score.desc(), DocumentChunk.chunk_index)
            .limit(top_k)
        )
        return [
            RetrievedChunk(
                chunk_id=c.id,
                document_id=c.document_id,
                document_name=name,
                content=c.content,
                page_no=c.page_no,
                section_path=c.section_path,
                score=float(n),
                sources=("title",),
            )
            for c, name, n in await self.session.execute(stmt)
        ]

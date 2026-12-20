"""文件名和段落标题参与融合：过滤公司名/泛化虚词、结合正文重合度并限制单文档刷屏。"""

from sqlalchemy import select, func, case, or_
from app.db.models import Document, DocumentChunk
from app.db.repositories.chunk_repo import _permission_where, _published
from app.ingestion.local import terms
from app.retrieval.vector_retriever import RetrievedChunk

_GENERIC_TITLE_TOKENS = {
    "什么", "多少", "怎么", "如何", "哪些", "哪个", "是否", "能否", "可以", "需要",
    "分别", "以及", "同时", "如果", "请问", "一下", "一个", "目前", "现在", "具体",
    "根据", "结合", "综合", "对比", "比较", "分析", "计算", "属于", "涉及", "关于",
    "公司", "企业", "集团", "股份", "有限", "管理", "制度", "规范", "办法", "规定",
    "手册", "指南", "标准", "流程", "报告", "通知", "中华", "人民", "共和", "星图",
    "图数", "数科", "2025", "2026", "年度",
}


class TitleRetriever:
    def __init__(self, session):
        self.session = session

    async def search(self, query, top_k, *, permission_tags):
        all_tokens = sorted(terms(query), key=lambda s: (-len(s), s))
        tokens = [t for t in all_tokens if t not in _GENERIC_TITLE_TOKENS][:24]
        if not tokens:
            tokens = all_tokens[:12]
        if not tokens:
            return []

        title = func.lower(func.concat(Document.name, " ", DocumentChunk.section_path))
        body = func.lower(DocumentChunk.content)
        title_tests = [func.strpos(title, word) > 0 for word in tokens]
        body_tests = [func.strpos(body, word) > 0 for word in tokens]
        title_score = sum(case((test, 1), else_=0) for test in title_tests)
        body_score = sum(case((test, 1), else_=0) for test in body_tests)
        # 标题命中 + 正文命中联合排序，避免单靠文件名命中就把无关封面段顶到最前
        total_score = title_score * 2 + body_score
        min_title_hits = 2 if len(tokens) >= 4 else 1

        stmt = (
            select(DocumentChunk, Document.name, total_score)
            .join(Document, Document.id == DocumentChunk.document_id)
            .where(
                Document.status == "ready",
                _permission_where(permission_tags),
                _published(),
                or_(*title_tests),
                title_score >= min_title_hits,
                body_score >= 1,
            )
            .order_by(total_score.desc(), DocumentChunk.chunk_index)
            .limit(top_k * 4)
        )
        rows = (await self.session.execute(stmt)).all()
        picked: list[RetrievedChunk] = []
        per_doc: dict = {}
        for c, name, n in rows:
            cnt = per_doc.get(c.document_id, 0)
            if cnt >= 2:
                continue
            per_doc[c.document_id] = cnt + 1
            picked.append(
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
            )
            if len(picked) >= top_k:
                break
        return picked

"""按适用范围选择证据，并从隔离的 Markdown 表中投影可独立验证的单行。"""

import re
from collections import defaultdict
from sqlalchemy import or_, select

from app.db.models import Document, DocumentChunk, KnowledgeFact, Library
from app.core.scope import base_id
from app.db.repositories.chunk_repo import _permission_where, _published
from app.db.session import AsyncSessionLocal
from app.ingestion.local import terms
from app.retrieval.generic import TITLE_WORDS, tenant_name
from app.retrieval.vector_retriever import RetrievedChunk


def compact(value):
    return re.sub(r"[\s*_`]", "", value).casefold().replace("–", "-").replace("—", "-")


def approved_rows(content, facts):
    """仅接受两列且两格逐字对应已发布事实。任何冲突字段或目标值均不得输出。"""
    blocked = {
        compact(x)
        for f in facts
        if f.state != "active"
        for x in (f.subject, f.target)
        if x
    }
    active = {
        (compact(f.subject), compact(f.target)) for f in facts if f.state == "active"
    }
    for raw in content.splitlines():
        if not re.fullmatch(r"\s*\|[^|]+\|[^|]+\|\s*", raw):
            continue
        key, value = map(compact, raw.strip().strip("|").split("|"))
        if (key, value) in active and not any(b in key or b in value for b in blocked):
            yield raw.strip()


async def table_rows(db, tags, *, docs=None, ids=None, include_published=False):
    """检索只补充隔离表，复核历史行摘录时也检查后来整表获批的文档。"""
    stmt = (
        select(DocumentChunk, Document.name, KnowledgeFact)
        .select_from(DocumentChunk)
        .join(Document, Document.id == DocumentChunk.document_id)
        .join(KnowledgeFact, KnowledgeFact.chunk_id == DocumentChunk.id)
        .where(
            Document.status == "ready",
            Document.mime_type == "text/markdown",
            _permission_where(tags),
        )
    )
    if not include_published:
        stmt = stmt.where(~_published())
    if docs is not None:
        stmt = stmt.where(Document.id.in_(docs))
    if ids is not None:
        stmt = stmt.where(DocumentChunk.id.in_(ids))
    groups = defaultdict(list)
    for c, name, f in await db.execute(stmt):
        groups[c, name].append(f)
    return {
        c.id: (c, name, list(approved_rows(c.content, facts)))
        for (c, name), facts in groups.items()
    }


async def valid_projections(db, tags, quotes):
    if not quotes:
        return {}
    rows = await table_rows(db, tags, ids=list(quotes))
    return {
        cid: (c.page_no, name)
        for cid, (c, name, lines) in rows.items()
        if quotes[cid] and set(quotes[cid].splitlines()) <= set(lines)
    }


def general_policy(question, ranked, heads, library_name=""):
    """未指定单位的员工政策优先适用范围明确的通用手册，显式实体/版本/职级不套用此默认。"""
    tenant = tenant_name(library_name)
    if len(tenant) >= 2 and tenant in question:
        return None
    if not re.search(r"IT\s*服务", question, re.I) and re.search(
        r"[PM]\d", question, re.I
    ):
        return None
    if re.search(
        r"公司|集团|20\d\d|最新版|事故|线上|对照|不同制度|跨制度|《|驻客户",
        question,
        re.I,
    ):
        return None
    if not re.search(
        r"员工|工龄|请假|假期|年假|病假|产假|出差|差旅|驻外|餐补|报销|津贴|住宿|保险|医疗|福利|绩效|年终奖|IT\s*服务",
        question,
        re.I,
    ):
        return None
    keys = terms(question)
    for c in ranked[:6]:
        if (
            re.search(r"适用范围[：:]\s*全体", heads.get(c.document_id, ""))
            and len(keys & terms(c.document_name + c.content)) >= 2
        ):
            return c.document_id
    return None


def _context_chunk(chunk: DocumentChunk, name: str) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk.id,
        document_id=chunk.document_id,
        document_name=name,
        content=chunk.content,
        section_path=chunk.section_path,
        page_no=chunk.page_no,
        score=0,
        sources=("context",),
    )


async def _procedure_evidence(db, question, tags):
    """法规与内部流程同问时，独立定位办理动作，避免法规中的同义条款淹没流程文件。"""
    if not re.search(r"法律|法规|依法|法定", question):
        return None
    parts = [
        part
        for part in re.split(r"[？?；;。]", question)
        if re.search(
            r"(?:公司|企业|内部|单位)(?:的)?(?:流程|规定|制度|程序|要求|政策)", part
        )
    ]
    if not parts:
        return None
    words = sorted(
        w
        for w in terms(" ".join(parts)) - TITLE_WORDS
        if len(w) >= 2 and not w.isdigit()
    )[:24]
    if len(words) < 3:
        return None
    stmt = (
        select(DocumentChunk, Document.name)
        .join(Document)
        .where(
            Document.status == "ready",
            _permission_where(tags),
            _published(),
            Document.name.op("~*")("制度|规范|流程|指引|办法|手册|SOP|指南|细则"),
            or_(*(Document.name.icontains(w, autoescape=True) for w in words)),
        )
        .order_by(DocumentChunk.id)
        .limit(120)
    )
    keys = set(words)
    rows = (await db.execute(stmt)).all()
    if not rows:
        return None

    def relevance(row):
        return len(terms(row[0].content) & keys)

    chunk, name = best = max(rows, key=relevance)
    if relevance(best) < 3:
        return None
    return _context_chunk(chunk, name)


async def _branch_evidence(db, question, tags):
    """查找机构隶属关系的原文。地点在并列名单中时，向量检索可能只命中业务制度。"""
    branch = re.search(
        r"([一-鿿]{2,8})(研发中心|办事处|分公司|分部)", compact(question)
    )
    if not branch:
        return None
    # 仅用于召回线索。存在同名地点不代表制度适用，仍须逐句核验。
    place, kind = branch.groups()
    stmt = (
        select(DocumentChunk, Document.name)
        .join(Document)
        .where(
            Document.status == "ready",
            _permission_where(tags),
            _published(),
            DocumentChunk.content.contains(place),
            DocumentChunk.content.contains(kind),
        )
        .order_by(DocumentChunk.id)
        .limit(20)
    )
    for chunk, name in await db.execute(stmt):
        if re.search(
            rf"{place}(?:、[一-鿿]{{2,8}}){{0,8}}(?:设有|设立|建立|成立)?{kind}",
            compact(chunk.content),
        ):
            return _context_chunk(chunk, name)
    return None


async def refine(ranked, state):
    """保留可追溯的真实切片，优先覆盖子问题中的命名实体与属性。"""
    if not ranked:
        return ranked
    q = state["question"]
    tags = state.get("permissions")
    keys = terms(q)
    docs = {c.document_id for c in ranked[:12]}
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(DocumentChunk.document_id, DocumentChunk.content)
            .join(Document)
            .where(
                Document.id.in_(docs),
                DocumentChunk.chunk_index == 0,
                Document.status == "ready",
                _permission_where(tags),
                _published(),
            )
        )
        heads = {cid: content[:180] for cid, content in rows}
        library_name = await db.scalar(
            select(Library.name).where(Library.id == base_id.get())
        )
        preferred = general_policy(q, ranked, heads, library_name or "")
        # 一份通用手册只覆盖了一个子问时，不能据此丢弃其他已授权的专项制度。
        # 多子问保留各路候选，交给分目标精排与适用范围核验。
        if preferred and not (
            state.get("agent_plan_done") and len(state.get("sub_goals", [])) > 1
        ):
            return [c for c in ranked if c.document_id == preferred]
        projections = await table_rows(db, tags, docs=docs)
        supplements = []
        if state.get("agent_plan_done"):
            for lookup in (_branch_evidence, _procedure_evidence):
                hit = await lookup(db, q, tags)
                if hit:
                    supplements.append(hit)
        for cid, (c, name, lines) in projections.items():
            matches = [
                line for line in lines if compact(line.split("|")[1]) in compact(q)
            ]
            if matches:
                supplements.append(
                    RetrievedChunk(
                        chunk_id=cid,
                        document_id=c.document_id,
                        document_name=name,
                        content="\n".join(matches),
                        page_no=None,
                        section_path=None,
                        score=0,
                        sources=("approved_row",),
                    )
                )
        # 型号比较或事故整改等问题的主文档可能被同一份摘要挤出。补齐明确匹配的实体行。
        tokens = set(re.findall(r"[a-z]+\d+[a-z0-9-]*", q.lower()))
        teams = set(re.findall(r"[一-鿿]{2}团队", q))
        if tokens or teams:
            stmt = (
                select(DocumentChunk, Document.name)
                .join(Document)
                .where(
                    Document.status == "ready", _permission_where(tags), _published()
                )
            )

            stmt = stmt.where(
                or_(
                    *[Document.name.icontains(t, autoescape=True) for t in tokens],
                    *[DocumentChunk.content.contains(t) for t in teams],
                )
            ).limit(150)
            pool = {}
            for c, name in await db.execute(stmt):
                weight = (
                    len(terms(c.content) & keys)
                    + sum(t in c.content for t in teams) * 3
                )
                if weight >= 3 and weight > pool.get(name, (0, None))[0]:
                    pool[name] = (weight, c)
            for name, (weight, c) in sorted(pool.items(), key=lambda e: -e[1][0])[:3]:
                supplements.append(
                    RetrievedChunk(
                        chunk_id=c.id,
                        document_id=c.document_id,
                        document_name=name,
                        content=c.content,
                        page_no=c.page_no,
                        section_path=c.section_path,
                        score=0,
                        sources=("attribute",),
                    )
                )
    original = {c.chunk_id: c for c in ranked}
    order = [ranked[0], *supplements, *ranked]
    return list({c.chunk_id: original.get(c.chunk_id, c) for c in order}.values())

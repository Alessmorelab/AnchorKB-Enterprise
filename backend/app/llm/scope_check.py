"""核对原文是否适用于问题限定的对象，防止把一处的规定当成另一处的答案。"""

import re
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import func, or_, select

from app.core.scope import base_id
from app.db.models import Alias, Document, DocumentChunk, Library
from app.db.repositories.chunk_repo import _permission_where, _published
from app.db.session import AsyncSessionLocal
from app.retrieval.generic import tenant_name
from app.retrieval.vector_retriever import RetrievedChunk

_GAP = re.compile(
    r"(?:没有|未|无法|不能)[^。；]{0,24}(?:提到|提及|涉及|包含|提供|披露|说明|规定|确定|找到|判断|确认)|不适用|[仅只]适用"
)
_GENERIC = re.compile(
    r"我们|咱们|你们|我司|本部|总部|(?:分|子|总)?公司|集团|企业|单位|股份|有限|分支机构|研发中心|中心|办事处|分部|旗下|下属|[该本的“”\"'《》]"
)
_ORGANIZATION = re.compile(r"机构|部门|分支|子公司|分公司|办事处|分部")
_YEAR = re.compile(r"(?:19|20)\d\d")


class Scope(BaseModel):
    keyword: str = Field(description="限定词，逐字取自问题")
    kind: str = Field(
        description="分支机构（子公司、分公司、办事处等）/ 部门 / 人员类别 / 制度版本 / 期间 / 其他"
    )
    applies: StrictBool = Field(
        description="原文规定是否适用于该限定。面向全体或某类对象的规定，且该限定明确属于其中，算适用"
    )
    disclosed: StrictBool = Field(
        default=False, description="回答是否已写明没有该限定的资料"
    )


def compact(text: str) -> str:
    return re.sub(r"[\s*|]+", "", text).lower()


async def organization() -> str:
    async with AsyncSessionLocal() as session:
        name = await session.scalar(
            select(Library.name).where(Library.id == base_id.get())
        )
    return compact(tenant_name(name or ""))


async def mentioned(
    words: set[str],
    permissions: list[str] | None,
    documents: set[UUID] | None = None,
) -> bool:
    """任一词是否出现在用户可见的资料或已登记的别名中。documents 用于限定文档。"""
    content = func.lower(func.replace(DocumentChunk.content, " ", ""))
    name = func.lower(func.replace(Document.name, " ", ""))
    query = (
        select(DocumentChunk.id)
        .join(Document)
        .where(
            _permission_where(permissions),
            Document.status == "ready",
            _published(),
            or_(*(func.strpos(text, w) > 0 for w in words for text in (content, name))),
        )
        .limit(1)
    )
    if documents is not None:
        query = query.where(Document.id.in_(documents))
    async with AsyncSessionLocal() as session:
        if await session.scalar(query) is not None:
            return True
        if documents is not None:
            return False
        alias = select(Alias.alias).where(
            Alias.library_id == base_id.get(),
            or_(
                func.lower(Alias.alias).in_(words),
                func.lower(Alias.canonical).in_(words),
            ),
        )
        return await session.scalar(alias.limit(1)) is not None


def _discloses(answer: str, item: Scope, core: str) -> bool:
    # 披露缺口只能解释缺口本身，不能给其余句子中的肯定性规定放行。
    # 独立的引用编号和“对于某部门，”这样的引导语不算结论。
    text = re.sub(r"\[\d+\]", "", answer)
    lead = re.compile(
        rf"(?:对于|针对|关于|就)?{re.escape(compact(item.keyword))}(?:而言|来说)?"
    )
    clauses = [
        clause
        for part in re.split(r"[。！？!?；;，,\n]", text)
        if (clause := compact(part)) and not lead.fullmatch(clause)
    ]
    return (
        bool(clauses)
        and (item.disclosed or core in compact(answer))
        and all(_GAP.search(clause) for clause in clauses)
    )


async def scope_issues(
    question: str,
    answer: str,
    scopes: list[Scope],
    chunks: list[RetrievedChunk],
    permissions: list[str] | None,
) -> list[str]:
    if not scopes:
        return []
    asked = compact(question)
    evidence = compact(" ".join(f"{c.document_name} {c.content}" for c in chunks))
    tenant = await organization()
    issues = []
    for item in scopes:
        # “其他”多为客户类型、目的地等普通条件，由逐句核验判断
        organization_scope = _ORGANIZATION.search(item.kind)
        if "其他" in item.kind and not organization_scope:
            continue
        keyword = compact(item.keyword)
        core = _GENERIC.sub("", keyword.replace(tenant, "") if tenant else keyword)
        # 只核对问题中真实出现、且能与本组织区分开的限定
        if len(core) < 2 or keyword not in asked or _discloses(answer, item, core):
            continue
        year = _YEAR.search(core)
        if organization_scope:
            # 资料从未提到的分支机构，不能默认适用通用规定
            words = {keyword, core}
            missing = not any(w in evidence for w in words) and not await mentioned(
                words, permissions
            )
        elif "版本" in item.kind and year:
            missing = not await mentioned(
                {year.group()}, permissions, {c.document_id for c in chunks}
            )
        else:
            missing = False
        if missing:
            issues.append(f"资料中没有“{item.keyword}”，不能用其他对象的规定作答")
        elif not item.applies:
            issues.append(f"原文没有说明适用于“{item.keyword}”")
    return issues

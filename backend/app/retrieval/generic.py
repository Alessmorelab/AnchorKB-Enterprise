"""检索时应忽略的泛化词。组织名称取自知识库名，不在代码中写死。"""

import re

from sqlalchemy import select

from app.core.scope import base_id
from app.db.models import Library
from app.ingestion.local import terms

_QUESTION_WORDS = {
    "什么", "多少", "怎么", "如何", "哪些", "哪个", "是否", "可以", "需要", "分别",
    "以及", "同时", "如果", "公司", "企业", "管理", "制度", "规范", "规定", "办法",
}
TITLE_WORDS = _QUESTION_WORDS | {
    "能否", "请问", "一下", "一个", "目前", "现在", "具体", "根据", "结合", "综合",
    "对比", "比较", "分析", "计算", "属于", "涉及", "关于", "集团", "股份", "有限",
    "手册", "指南", "标准", "流程", "报告", "通知", "中华", "人民", "共和", "年度",
}
GRAPH_WORDS = _QUESTION_WORDS | {"客户", "员工", "系统"}


def tenant_name(library_name: str) -> str:
    """知识库通常命名为“组织·用途”，取第一段作为组织名。"""
    return re.split(r"[·｜|：: /]", library_name.strip())[0]


async def tenant_terms(session) -> set[str]:
    """组织名几乎出现在每份文档中，没有区分度。"""
    name = await session.scalar(select(Library.name).where(Library.id == base_id.get()))
    return terms(tenant_name(name or ""))


def is_year(token: str) -> bool:
    return re.fullmatch(r"(?:19|20)\d{2}", token) is not None

"""对话意图轻量分流：处理问候、助手能力咨询与 RBAC 实时知识库目录查询。

设计边界：
- 仅拦截明确的寒暄、询问「你能做什么/你是谁/怎么用」或询问「知识库有哪些文档/内容」；
- 所有业务事实类与域外知识类问题一律返回 None，继续走完整的 RAG 检索与严格句级核验，绝不放松防幻觉标准；
- 所有目录统计严格经过 `_permission_where(permissions)` 过滤，确保不会向无权限角色泄露文档标题。
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.scope import base_id
from app.db.models import Document, Library
from app.db.repositories.chunk_repo import _permission_where

_GREETING_RE = re.compile(
    r"^(?:你好|您好|嗨|哈喽|早上好|下午好|晚上好|在吗|在不在|hi|hello|hey|yo)[！!。.?？\s]*$",
    re.IGNORECASE,
)

_CAPABILITY_RE = re.compile(
    r"^(?:请问|想问下|问一下)?(?:你|系统|这个助手|这个知识库|ai|agent)?(?:能|可以|会|支持)(?:做什么|干什么|干嘛|帮我做什么|帮我干嘛|提供什么(?:功能|服务)|查什么|回答什么)(?:呢|呀|啊|吗)?[？?！!。.\s]*$"
    r"|^(?:你是谁|介绍一下你自己|自我介绍|你有什么功能|功能介绍|怎么用|使用说明|帮助|help)[？?！!。.\s]*$",
    re.IGNORECASE,
)

_CATALOG_RE = re.compile(
    r"^(?:请问|帮我看看|查一下)?(?:当前|这个)?知识库(?:里|中)?(?:有|包含|收录了|都有)(?:哪些|什么)(?:文档|资料|文件|制度|内容|数据|报告)(?:呢|呀|吗)?[？?！!。.\s]*$"
    r"|^(?:列出|查看|展示)(?:一下)?(?:知识库|所有|全部)?(?:文档|目录|清单)[？?！!。.\s]*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class IntentReply:
    intent: str
    answer: str
    step: dict


def classify_conversational_intent(question: str) -> str | None:
    text = question.strip()
    if not text or len(text) > 40:
        return None
    if _GREETING_RE.match(text):
        return "greeting"
    if _CAPABILITY_RE.match(text):
        return "capability"
    if _CATALOG_RE.match(text):
        return "catalog"
    return None


def _categorize_doc(name: str) -> str:
    if name.startswith(("中华人民共和国", "国务院")):
        return "国家核心法律法规"
    if any(k in name for k in ("财报", "财务", "预算", "应收", "折旧", "报销", "差旅", "并购", "投资")):
        return "财务、预算与报销"
    if any(k in name for k in ("治理", "信息披露", "合同", "商业秘密", "知识产权", "数据分类", "采购", "反舞弊", "隐私")):
        return "公司治理、法务与合规"
    if any(k in name for k in ("员工", "职级", "OKR", "绩效", "限制性股票", "RSU", "入职", "离职", "福利", "考勤", "办公")):
        return "人力、薪酬与行政"
    if any(k in name for k in ("架构", "网关", "接口", "PostgreSQL", "发布", "故障", "事故复盘", "安全", "研发", "IT服务", "产品技术规格")):
        return "研发、架构与安全运维"
    if any(k in name for k in ("定价", "POC", "招投标", "工单", "售后", "客户")):
        return "产品定价、商务与交付"
    return "通用文档"


def _title(name: str) -> str:
    """去掉扩展名和编号前缀，便于放进问句。"""
    return re.sub(r"^\d+[-_.、]\s*", "", re.sub(r"\.[A-Za-z]{2,8}$", "", name))


def _sample_questions(groups: dict[str, list[str]]) -> str:
    """用当前用户可见的文档生成示例，不同分类各取一份。"""
    titles = [_title(items[0]) for items in groups.values()][:3]
    if not titles:
        return "上传文档后，可以直接针对其中的内容提问。"
    questions = [f"《{titles[0]}》主要规定了什么？"]
    if len(titles) > 1:
        questions.append(f"《{titles[1]}》里有哪些关键数字和适用条件？")
    if len(titles) > 2:
        questions.append(f"《{titles[0]}》和《{titles[2]}》有哪些相互关联的要求？")
    return "\n".join(f"{i}. *{q}*" for i, q in enumerate(questions, 1))


async def try_handle_conversational_intent(
    question: str,
    permissions: list[str] | None,
    session: AsyncSession,
) -> IntentReply | None:
    intent = classify_conversational_intent(question)
    if intent is None:
        return None

    lib_name = (
        await session.scalar(select(Library.name).where(Library.id == base_id.get()))
        or "企业知识库"
    )
    where = _permission_where(permissions)
    doc_names = list(
        (
            await session.scalars(
                select(Document.name)
                .where(where, Document.status == "ready")
                .order_by(Document.name)
            )
        ).all()
    )

    groups: dict[str, list[str]] = {}
    for name in doc_names:
        groups.setdefault(_categorize_doc(name), []).append(name)

    if intent == "catalog":
        lines = [
            f"当前知识库 **「{lib_name}」** 中，按你的账号权限共可访问 **{len(doc_names)} 份** 已就绪文档：",
            "",
        ]
        for cat, items in groups.items():
            preview = "、".join(items[:6])
            more = f" 等 {len(items)} 份" if len(items) > 6 else f"（{len(items)} 份）"
            lines.append(f"- **{cat}**：{preview}{more}")
        lines.append("")
        lines.append("你可以直接针对上述任意制度、财报表格、技术架构或法律法规提问，我会定位原文并附带可点击引用。")
        answer = "\n".join(lines)
        reason = f"识别为知识库目录盘点请求，按 RBAC 权限汇总当前可见的 {len(doc_names)} 份文档"
    else:
        cat_summary = "、".join(f"{cat}（{len(items)} 份）" for cat, items in groups.items())
        greeting_prefix = "你好！" if intent == "greeting" else ""
        answer = (
            f"{greeting_prefix}我是 **「{lib_name}」** 的企业级 AI 知识库 Agent 助手"
            f"（当前按你的账号权限可检索 **{len(doc_names)} 份** 已编译文档）。\n\n"
            f"### 我可以帮你做什么\n"
            f"- **多文档跨制度推理**：自动将复杂问题拆解为多个子目标，并发检索制度、财报、架构与法规原文并综合解答；\n"
            f"- **原文精准溯源（PDF 金框定位）**：每条关键结论均附带 `[N]` 引用编号，点击即可在右侧直接高亮定位 PDF 原页或段落；\n"
            f"- **知识图谱与 Wiki 冲突感知**：遍历系统上下游依赖、团队归属，并自动提示待审批的组织/制度版本冲突；\n"
            f"- **精确沙箱数值计算**：对财报同比、研发费用率、审批金额、折旧年限等数值自动调用计算器核对，避免算错数；\n"
            f"- **RBAC 权限隔离与防幻觉核验**：严格按部门权限过滤可见内容，每句事实经过独立核验，知识库未覆盖的内容会诚实说明。\n\n"
            f"### 当前权限可见的知识范围\n"
            f"{cat_summary or '当前库暂无已就绪文档，请先在「文档资产」页面上传文档。'}\n\n"
            f"### 你可以直接这样问我\n{_sample_questions(groups)}"
        )
        reason = f"识别为助手能力咨询/问候，基于当前权限可见的 {len(doc_names)} 份文档生成引导回复"

    step = {
        "round": 1,
        "action": "proceed",
        "tool": "intent_router",
        "thought": "检测到通用问候 / 助手能力或目录盘点意图，无需触发知识库拒答闸门",
        "reason": reason,
        "route": "original",
        "query": question,
        "observation": f"当前权限可见 {len(doc_names)} 份文档（{len(groups)} 个分类），已直接生成引导回复",
        "sufficient": True,
        "duration_ms": 5,
        "status": "done",
    }
    return IntentReply(intent=intent, answer=answer, step=step)

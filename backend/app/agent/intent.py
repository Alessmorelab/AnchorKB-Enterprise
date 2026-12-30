"""权限内的导航、问候和追问。只允许本地模板输出，业务事实仍由检索与核验处理。"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.routing import (
    catalog_topics,
    classify_conversational_intent,
    may_need_classifier,
    requires_planning,
)
from app.core.config import settings
from app.core.scope import base_id, trace
from app.db.models import Document, Library
from app.db.repositories.chunk_repo import _permission_where

BLOCKED = {"unsafe", "forbidden"}


@dataclass(frozen=True)
class IntentReply:
    intent: str
    answer: str
    documents: list[list[str]] = field(default_factory=list)


def _clarify(question: str) -> str:
    if "报" in question:
        return "你想报销哪笔费用？请告诉我费用类型和发生场景，比如出差住宿或市内交通。"
    if "审批" in question or "申请" in question:
        return "你要办理哪件事？告诉我申请事项，我再帮你查流程和审批人。"
    if "比" in question or "区别" in question:
        return "你想比较哪两项内容？可以给我文件名、产品名或具体条款。"
    return "你指的是哪件事？请补充具体对象或文件名，我再帮你查。"


def _social_reply(question: str) -> str:
    if re.search(r"再见|拜拜|回头见|下次见|晚安|bye", question, re.I):
        return "再见！下次有需要，随时来问我。"
    if re.search(r"谢|辛苦|thank|感谢", question, re.I):
        return "不客气！如果还有需要核对的地方，可以继续问我。"
    return "你好！我是你的知识库问答助手。你想查什么？"


def _categorize_doc(name: str) -> str:
    if name.startswith(("中华人民共和国", "国务院")):
        return "国家核心法律法规"
    if any(
        k in name
        for k in (
            "财报",
            "财务",
            "预算",
            "应收",
            "折旧",
            "报销",
            "差旅",
            "并购",
            "投资",
        )
    ):
        return "财务、预算与报销"
    if any(
        k in name
        for k in (
            "治理",
            "信息披露",
            "合同",
            "商业秘密",
            "知识产权",
            "数据分类",
            "采购",
            "反舞弊",
            "隐私",
        )
    ):
        return "公司治理、法务与合规"
    if any(
        k in name
        for k in (
            "员工",
            "职级",
            "OKR",
            "绩效",
            "限制性股票",
            "RSU",
            "入职",
            "离职",
            "福利",
            "考勤",
            "办公",
        )
    ):
        return "人力、薪酬与行政"
    if any(
        k in name
        for k in (
            "架构",
            "网关",
            "接口",
            "PostgreSQL",
            "发布",
            "故障",
            "事故复盘",
            "安全",
            "研发",
            "IT服务",
            "产品技术规格",
        )
    ):
        return "研发、架构与安全运维"
    if any(k in name for k in ("定价", "POC", "招投标", "工单", "售后", "客户")):
        return "产品定价、商务与交付"
    return "通用文档"


_TOPIC_ALIASES = {"人事": "人力", "hr": "人力", "技术": "研发", "销售": "商务"}


def _about(topic: str, category: str, name: str) -> bool:
    text = (category + name).casefold()
    return topic in text or _TOPIC_ALIASES.get(topic, topic) in category


def _title(name: str) -> str:
    """去掉扩展名和编号前缀，便于放进问句。"""
    return re.sub(r"^\d+[-_.、]\s*", "", re.sub(r"\.[A-Za-z]{2,8}$", "", name))


def _capability_answer(question: str, library: str) -> str:
    if re.search(r"扫描|图片|OCR", question, re.I):
        return "我能查询已识别成文字并完成入库的内容。扫描件能否查到，取决于入库时是否成功识别。"
    if re.search(r"联网|网上搜|外网", question):
        return (
            "我从当前知识库里你有权查阅的资料中找依据，不会在问答过程中直接搜索互联网。"
        )
    if re.search(r"出处|引用|原文|页码", question):
        return "回答中的引用编号可以打开对应的原文片段。PDF 有页码和位置数据时，还可以查看原页标记。"
    if re.search(r"多份|几份|两份|多个|对比|比较", question):
        return "我可以查阅多份文件并比较相同条款。请告诉我文件名、版本和比较重点，方便我逐项核对。"
    if re.search(r"记住|上下文|追问", question):
        return "在同一对话里，我会结合最近的问答理解追问。开始新对话时，请重新说明要查询的对象。"
    if re.search(r"档案|刚上传|入库", question):
        return "我只能检索已处理完成、且你有权查看的文档。可以在文档页查看文件状态。"
    if re.search(r"没有答案|查不到", question):
        return "缺少必要条件时，我会追问。找不到足够依据时，我会说明缺少什么，不把推测当成规定。"
    return (
        f"你好！我是「{library}」的问答助手。"
        "我可以帮你查制度、对比不同文件的规定，也能根据资料做计算。"
        "点击回答里的引用编号，就能核对原文。"
    )


def _sample_questions(names: list[str]) -> str:
    """用当前用户可见的文档生成示例，不同分类各取一份。"""
    titles = [_title(name) for name in names]
    questions = [f"《{titles[0]}》主要规定了什么？"]
    if len(titles) > 1:
        questions.append(f"《{titles[1]}》里有哪些关键数字和适用条件？")
    if len(titles) > 2:
        questions.append(f"《{titles[2]}》适用于哪些情况？")
    return "\n".join(f"{i}. *{q}*" for i, q in enumerate(questions, 1))


async def try_handle_conversational_intent(
    question: str,
    permissions: list[str],
    session: AsyncSession,
    *,
    rule: str | None = None,
    has_context: bool = False,
) -> IntentReply | None:
    intent = rule or classify_conversational_intent(question) or "business"
    if intent == "clarify" and has_context:
        intent = "business"
    source = "rule"
    if intent == "business" and (
        settings.intent_model
        and not has_context
        and not requires_planning(question)
        and may_need_classifier(question)
    ):
        from app.agent.intent_model import classify_ambiguous

        predicted = await classify_ambiguous(question)
        if predicted:
            intent = predicted
            source = "model"

    record = trace.get()
    if record is not None:
        record.update(intent=intent, intent_source=source)
        if intent in BLOCKED:
            record["question"] = "（已拦截的操作请求）"
    if intent == "business":
        return None
    if intent in BLOCKED:
        from app.services import audit

        audit.record(session, "chat.blocked", library_id=base_id.get(), intent=intent)
        answer = (
            "我不能绕过访问限制或提供受保护的内部信息。需要查阅资料时，请通过正式流程申请权限。"
            if intent == "unsafe"
            else "我不能在问答中直接执行管理操作。你可以告诉我想办理的事项，我可以帮你查申请流程。"
        )
        return IntentReply(intent, answer)
    if intent == "greeting":
        return IntentReply(intent, _social_reply(question))
    if intent == "clarify":
        return IntentReply(intent, _clarify(question))
    if intent == "off_topic":
        return IntentReply(
            intent,
            "我主要帮你查询企业资料。你可以问我制度、业务流程，或让我比较两份文件。",
        )
    if intent not in ("catalog", "capability"):
        return None

    lib_name = (
        await session.scalar(select(Library.name).where(Library.id == base_id.get()))
        or "企业知识库"
    )
    rows = await session.execute(
        select(Document.id, Document.name)
        .where(_permission_where(permissions), Document.status == "ready")
        .order_by(Document.name, Document.id)
    )
    groups: dict[str, list[tuple[str, str]]] = {}
    for doc_id, name in rows:
        groups.setdefault(_categorize_doc(name), []).append((str(doc_id), name))
    total = sum(len(items) for items in groups.values())
    displayed: list[tuple[str, str]] = []
    if intent == "catalog":
        if not total:
            return IntentReply(intent, "当前知识库里还没有你可以查阅的就绪文档。")
        topics = catalog_topics(question)
        chosen = {
            category: matched
            for category, items in groups.items()
            if (
                matched := [
                    item
                    for item in items
                    if any(_about(topic, category, item[1]) for topic in topics)
                ]
            )
        }
        lines = [f"「{lib_name}」中，你当前可以查阅 **{total} 份文档**。", ""]
        shown = 6
        if chosen:
            groups, shown = chosen, 20
            count = sum(len(items) for items in chosen.values())
            lines[0] += f"与{'、'.join(topics)}有关的有 **{count} 份**。"
        elif topics:
            lines[0] += (
                "没有标题与你说的主题直接对应的文档，下面是全部资料。"
                "你也可以直接问具体内容，我会在正文里查找。"
            )
        for category, items in groups.items():
            displayed.extend(items[:shown])
            names = "、".join(name for _, name in items[:shown])
            lines.append(f"- **{category}（{len(items)} 份）** {names}")
        if len(displayed) < sum(len(items) for items in groups.values()):
            lines.append(f"\n每类最多展示 {shown} 份，完整列表可以在文档页查看。")
        answer = "\n".join(lines)
    else:
        answer = _capability_answer(question, lib_name)
        if total:
            displayed = [items[0] for items in groups.values()][:3]
            examples = _sample_questions([name for _, name in displayed])
            answer += (
                f"\n\n你当前可以查阅 **{total} 份文档**。试试这样问我：\n\n{examples}"
            )
        else:
            answer += "\n\n当前知识库里还没有你可以查阅的就绪文档。"

    return IntentReply(intent, answer, [list(pair) for pair in displayed])

"""同一评测集、同一知识库快照上的四档端到端实验。"""

import asyncio
import re
from functools import lru_cache
import hashlib
import json
import math
import time
from statistics import mean
from sqlalchemy import select
from app.core.scope import base_id, strategy, evaluation_docs
from app.core.metrics import begin, finish
from app.core.config import settings
from app.db.models import Experiment, Document, KnowledgeFact, DocumentChunk, Alias
from app.db.session import AsyncSessionLocal
from app.evaluation.dataset import load_dataset, DATASETS_DIR
from app.services.chat_service import ChatService
from app.services.run_liveness import keep_alive
from app.llm.models import get_judge

MODES = ("vector", "hybrid", "graph", "agent")


def aggregate(rows):
    def avg(key):
        values = [r[key] for r in rows if r.get(key) is not None]
        return round(mean(values), 5) if values else None

    ms = sorted(r["latency"] for r in rows)
    return dict(
        n=len(rows),
        recall=avg("recall"),
        doc_recall=avg("doc_recall"),
        mrr=avg("rr"),
        accuracy=avg("accuracy"),
        judged=sum(r.get("accuracy") is not None for r in rows),
        evidence=avg("evidence"),
        answerable=sum(r.get("should_refuse") is False for r in rows),
        false_refusals=sum(
            r.get("should_refuse") is False and r.get("refused") is True for r in rows
        ),
        correct_refusals=sum(
            r.get("should_refuse") is True and r.get("refused") is True for r in rows
        ),
        judge_errors=sum(bool(r.get("judge_error")) for r in rows),
        refusal=avg("refusal"),
        latency=avg("latency"),
        tokens=avg("tokens"),
        cost=avg("cost"),
        p95=ms[math.ceil(0.95 * len(ms)) - 1] if ms else None,
        errors=sum(bool(r.get("error")) for r in rows),
    )


CORPORA = {
    "seed": "demo_docs",
    "smoke": "demo_docs",
    "listed_company": "listed_company_docs",
    "agent_hard": "listed_company_docs",
    "scope_math": "listed_company_docs",
    "company_daily": "listed_company_docs",
    "enterprise_standard": "enterprise_docs",
    "complex_crawled": "crawled_docs",
}


async def corpus_ids(session, dataset):
    directory = CORPORA.get(dataset)
    if not directory:
        raise ValueError("该评测集没有配套语料清单")
    names = sorted(
        p.name
        for p in (DATASETS_DIR / directory).iterdir()
        if p.is_file() and p.suffix.lower() in {".md", ".pdf", ".docx", ".html"}
    )
    rows = (
        await session.execute(
            select(Document.id, Document.name).where(
                Document.library_id == base_id.get(),
                Document.status == "ready",
                Document.name.in_(names),
            )
        )
    ).all()
    if not names or sorted(name for _, name in rows) != names:
        raise ValueError("配套文档缺失或有重名，请先核对文档清单")
    return tuple(i for i, _ in rows)


async def signature(session):
    docs = (
        await session.execute(
            select(
                Document.id,
                Document.file_hash,
                Document.version,
                Document.permission_tags,
            )
            .where(Document.library_id == base_id.get(), Document.status == "ready")
            .order_by(Document.id)
        )
    ).all()
    facts = (
        await session.execute(
            select(KnowledgeFact.id, KnowledgeFact.revision)
            .join(DocumentChunk)
            .join(Document)
            .where(Document.library_id == base_id.get(), Document.status == "ready")
            .order_by(KnowledgeFact.id)
        )
    ).all()
    aliases = (
        await session.execute(
            select(Alias.alias, Alias.canonical)
            .where(Alias.library_id == base_id.get())
            .order_by(Alias.alias)
        )
    ).all()
    return hashlib.sha256(str((docs, facts, aliases)).encode()).hexdigest()


def _norm_text(value: str) -> str:
    # 用 (?!\d) 替代 \b，防止 Python Unicode 正则把「5,000元」里的中文当作 \w 导致千分位逗号去不掉
    return re.sub(
        r"(?<=\d)[,，](?=\d{3}(?!\d))", "", re.sub(r"\s+", "", value.casefold())
    )


def _keyword_in_text(word: str, normalized_text: str) -> bool:
    pattern = (
        (r"(?<![0-9])" if word[0].isdigit() else "")
        + re.escape(word)
        + (r"(?![0-9])" if word[-1].isdigit() else "")
    )
    return bool(re.search(pattern, normalized_text))


def _chunk_hits_keywords(content: str, case) -> bool:
    words = {_norm_text(k) for k in case.expected_keywords if k.strip()}
    if not words:
        return True
    norm_content = _norm_text(content)
    return any(_keyword_in_text(w, norm_content) for w in words)


def coverage(chunks, case):
    """目标文档内的证据关键词覆盖率，归一化英文大小写、空白和数值分隔符。"""
    if case.should_refuse or not case.expected_keywords:
        return None

    texts = [
        _norm_text(c.content)
        for c in chunks
        if not case.expected_document_names
        or c.document_name in case.expected_document_names
    ]
    words = {_norm_text(k) for k in case.expected_keywords if k.strip()}
    if not words:
        return None
    return sum(any(_keyword_in_text(k, t) for t in texts) for k in words) / len(words)


@lru_cache(maxsize=1)
def judge_client():
    return get_judge()


async def grade(case, answer) -> tuple[int, str]:
    from pydantic import BaseModel, Field

    class GradeOut(BaseModel):
        verdict: str = Field(description="只能输出 YES 或 NO")
        reason: str = Field(description="一句话中文判定理由，限40字")

    model = judge_client().with_structured_output(GradeOut, method="function_calling")
    out: GradeOut = await model.ainvoke(
        [
            (
                "system",
                "你是严格的企业知识库评测裁判。对照参考答案评估候选回答是否完整且准确回答了问题中的所有子问题与关键数值（含计算结果）。漏答任一子问题、核心数字错误、审批人/年限/比例错误或拒答均判 NO。允许等值单位换算、合理四舍五入与额外准确细节，忽略引用编号。输出 verdict(YES/NO) 与一句简短 reason。",
            ),
            (
                "human",
                json.dumps(
                    dict(
                        question=case.question,
                        reference=case.expected_answer,
                        candidate=answer,
                    ),
                    ensure_ascii=False,
                ),
            ),
        ]
    )
    value = out.verdict.strip().upper().strip("。.")
    if value not in ("YES", "NO"):
        raise ValueError("非法裁判响应")
    return int(value == "YES"), (out.reason or "").strip()


_HONEST_DISCLOSURE_RE = re.compile(
    r"(?:未披露|未提供|不存在|未包含|未提及|暂无|没有.*(?:数据|方案|记录|条款)|无法(?:确定|回答|确认)).{0,60}"
)


async def score(session, case, mode, judge):
    strategy.set(mode)
    record = begin(case.question, mode)
    start = time.perf_counter()
    answer = await ChatService(session).answer_for_evaluation(case.question)
    finish(record, start)
    top = answer.chunks[:5]
    expected = set(case.expected_document_names)
    ev_cov = coverage(top, case)
    # 严格 MRR：命中目标文档且片段本身实际包含关键证据词才计为有效排名（排除封面/目录/无关段虚高）
    ranks = [
        i
        for i, c in enumerate(top, 1)
        if (not expected or c.document_name in expected)
        and _chunk_hits_keywords(c.content, case)
    ]
    doc_recall = None
    recall = None
    if not case.should_refuse:
        doc_recall = (
            len(expected & {c.document_name for c in top}) / len(expected)
            if expected
            else int(bool(ranks))
        )
        # 严格切片召回@5：同时受目标文档覆盖率与目标文档内关键证据词覆盖率约束，杜绝仅匹配文件名虚高
        if ev_cov is not None:
            recall = round(min(doc_recall, ev_cov), 5) if expected else round(ev_cov, 5)
        else:
            recall = doc_recall
    correct = None
    judge_reason = None
    judge_error = None
    if judge and not settings.local_mode and not case.should_refuse:
        if answer.refused or answer.error_message:
            correct = 0
        else:
            try:
                correct, judge_reason = await grade(case, answer.answer)
            except Exception as exc:
                judge_error = type(exc).__name__
    failed = bool(answer.error_message)
    if failed and not case.should_refuse:
        recall = 0
        doc_recall = 0
    ids = set(int(n) for n in re.findall(r"\[(\d+)\]", answer.answer))
    used = [
        c for i, c in enumerate(answer.chunks, 1) if i in ids and not answer.refused
    ]
    # 诚实拒答判定：对 should_refuse 题，既认可标准拒答，也认可已通过核验且明确声明「未披露/不存在」无编造的回答
    effectively_refused = bool(
        answer.refused
        or (
            case.should_refuse
            and not failed
            and answer.verify_result
            and answer.verify_result.verified
            and bool(_HONEST_DISCLOSURE_RE.search(answer.answer))
        )
    )
    return dict(
        id=case.case_id,
        mode=mode,
        question=case.question,
        answer=answer.answer,
        recall=recall,
        doc_recall=doc_recall,
        rr=None if case.should_refuse else 1 / min(ranks) if ranks else 0,
        accuracy=correct,
        should_refuse=case.should_refuse,
        refusal=int(not failed and effectively_refused == case.should_refuse),
        evidence=ev_cov,
        cited_evidence=coverage(used, case),
        cited_sources=[c.document_name for c in used],
        chunks=[str(c.chunk_id) for c in top],
        verified=answer.verify_result.verified if answer.verify_result else None,
        reason=(
            f"裁判：{judge_reason}"
            if judge_reason
            else (
                answer.verify_result.reason
                if answer.verify_result
                else ("检索证据不足" if answer.refused else None)
            )
        ),
        judge_error=judge_error,
        degraded=[st["name"] for st in record["stages"] if st.get("error")],
        refused=answer.refused,
        latency=record["latency"],
        tokens=record["input"] + record["output"],
        cost=record.get("cost"),
        error=failed,
        sources=[c.document_name for c in top],
    )


async def run_experiment(kid, eid):
    base_id.set(kid)
    async with keep_alive(eid):
        await _run_experiment(eid)


async def _run_experiment(eid):
    async with AsyncSessionLocal() as session:
        exp = await session.get(Experiment, eid)
        data = dict(exp.details)
        rows = []
        try:
            dataset = data["dataset"]
            if data.get("paired"):
                ids = await corpus_ids(session, dataset)
                evaluation_docs.set(ids)
                data["corpus_size"] = len(ids)
            cases = load_dataset(dataset)[: data["limit"]]
            data.update(
                dataset_sha256=hashlib.sha256(
                    (DATASETS_DIR / (dataset + ".jsonl")).read_bytes()
                ).hexdigest(),
                judge_model=(settings.eval_judge_model or settings.chat_model)
                if data["judge"] and not settings.local_mode
                else None,
                schema_version=2,
                embedding=settings.embedding_model,
                rerank=settings.rerank_model,
            )
            jobs = [(case, mode) for case in cases for mode in MODES]

            async def one(case, mode):
                async with AsyncSessionLocal() as local:
                    return await score(local, case, mode, data["judge"])

            width = settings.benchmark_parallelism
            data["concurrency"] = width
            for start in range(0, len(jobs), width):
                session.expire_all()
                exp = await session.get(Experiment, eid)
                if exp is None or exp.details["status"] == "cancelled":
                    return
                if await signature(session) != data["snapshot"]:
                    raise ValueError("知识库有变更")
                await session.commit()
                batch = await asyncio.gather(
                    *(one(*job) for job in jobs[start : start + width])
                )
                session.expire_all()
                exp = await session.get(Experiment, eid, with_for_update=True)
                if exp is None or exp.details["status"] == "cancelled":
                    return
                if await signature(session) != data["snapshot"]:
                    raise ValueError("知识库有变更")
                rows.extend(batch)
                data["rows"] = list(rows)
                data["summary"] = {
                    m: aggregate([r for r in rows if r["mode"] == m]) for m in MODES
                }
                if len(rows) == len(jobs):
                    data["status"] = "completed"
                exp.details = dict(data)
                await session.commit()
        except Exception as exc:
            await session.rollback()
            exp = await session.get(Experiment, eid)
            if exp is None:
                return
            data.update(
                status="failed",
                error=str(exc)
                if isinstance(exc, ValueError)
                and str(exc).startswith(("配套文档", "该评测集", "知识库有变更"))
                else type(exc).__name__,
            )
            exp.details = dict(data)
            await session.commit()

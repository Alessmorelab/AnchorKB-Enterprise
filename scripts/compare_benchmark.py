"""按 README 全库口径复测，每题每档仅跑一次，不创建实验记录。

在仓库根目录运行（调用计费模型）：
./scripts/cloud.sh compare-benchmark \
    --modes vector hybrid graph agent --out data/bench-before
"""

import argparse
import asyncio
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASETS = ("agent_hard", "scope_math")
MODES = ("vector", "hybrid", "graph", "agent")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="data 下的新目录")
    parser.add_argument("--modes", nargs="+", choices=MODES, required=True)
    parser.add_argument("--datasets", nargs="+", choices=DATASETS, default=DATASETS)
    parser.add_argument("--library", type=int, default=1)
    parser.add_argument(
        "--expected-documents",
        type=int,
        default=82,
        help="校验就绪文档数，历史快照 82（默认），新企业库 71。",
    )
    parser.add_argument("--concurrency", type=int, choices=range(1, 13), default=4)
    args = parser.parse_args()
    args.out = (ROOT / args.out).resolve()
    if (ROOT / "data").resolve() not in args.out.parents or args.out.exists():
        parser.error("--out 必须是仓库 data 下尚不存在的目录")
    for values in (args.modes, args.datasets):
        if len(set(values)) != len(values):
            parser.error("请勿重复指定策略或题集")
    return args


def write_json(path, data):
    # 每批都保留已完成的明细，意外中断时不会留下半个 JSON。
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


async def run(args):
    from sqlalchemy import func, select

    from app.core.config import settings
    from app.core.scope import base_id, evaluation_docs, search_docs, trace
    from app.db.models import Document
    from app.db.session import AsyncSessionLocal
    from app.evaluation.dataset import DATASETS_DIR, load_dataset
    from app.services.benchmark import aggregate, score, signature

    if settings.local_mode or not settings.chat_api_key:
        raise SystemExit("请配置云端模型并关闭本地模式")
    base_id.set(args.library)
    evaluation_docs.set(None)
    search_docs.set(None)
    datasets = {name: load_dataset(name) for name in args.datasets}
    for name, cases in datasets.items():
        if len(cases) != 15 or len({c.case_id for c in cases}) != 15:
            raise SystemExit(f"{name} 应有 15 道不同题目")

    async with AsyncSessionLocal() as db:
        count = await db.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.library_id == args.library, Document.status == "ready")
        )
        if count != args.expected_documents:
            raise SystemExit(
                f"需要 {args.expected_documents} 份就绪文档，当前为 {count} 份，停止复测"
            )
        snapshot = await signature(db)

    async def check_snapshot():
        async with AsyncSessionLocal() as db:
            if await signature(db) != snapshot:
                raise SystemExit("知识库快照变化，本次复测无效")

    async def one(case, mode):
        async with AsyncSessionLocal() as db:
            row = await score(db, case, mode, judge=True)
            record = trace.get() or {}
            row["rerank_calls"] = record.get("rerank_calls")
            row["rerank_tokens"] = record.get("rerank_tokens")
            return row

    width = args.concurrency
    meta = dict(
        status="running",
        started_at=datetime.now(UTC).isoformat(),
        git=git("rev-parse", "HEAD"),
        backend_dirty=bool(git("status", "--porcelain", "--", "backend/app")),
        library=args.library,
        snapshot=snapshot,
        corpus_size=count,
        paired=False,
        modes=args.modes,
        concurrency=width,
        model=settings.chat_model,
        judge=settings.eval_judge_model or settings.chat_model,
        judge_protocol="structured",
        embedding=settings.embedding_model,
        rerank=settings.rerank_model,
        verify_answer=settings.verify_answer_enabled,
        goal_rerank_timeout=getattr(settings, "agent_goal_rerank_timeout", None),
        files={
            name: hashlib.sha256(
                (DATASETS_DIR / f"{name}.jsonl").read_bytes()
            ).hexdigest()
            for name in datasets
        },
    )
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest = args.out / "manifest.json"
    write_json(manifest, meta)
    summary = {}
    print(args.out, meta["model"], meta["judge"], snapshot, flush=True)
    try:
        for mode in args.modes:
            summary[mode] = {}
            for name, cases in datasets.items():
                rows = []
                for start in range(0, len(cases), width):
                    await check_snapshot()
                    batch = cases[start : start + width]
                    rows.extend(await asyncio.gather(*(one(c, mode) for c in batch)))
                    write_json(args.out / f"{mode}_{name}.json", rows)
                    await check_snapshot()
                    stats = aggregate(rows)
                    summary[mode][name] = stats
                    write_json(args.out / "summary.json", summary)
                    print(mode, name, stats, flush=True)
                    if stats["errors"] + stats["judge_errors"] > 2:
                        raise SystemExit("本组异常超过两题，停止后续计费调用")
        meta["status"] = "completed"
    except BaseException as exc:
        meta.update(
            status="failed",
            error=str(exc) if isinstance(exc, SystemExit) else type(exc).__name__,
        )
        raise
    finally:
        meta["finished_at"] = datetime.now(UTC).isoformat()
        write_json(manifest, meta)


if __name__ == "__main__":
    asyncio.run(run(parse_args()))

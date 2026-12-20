"""抓取公开技术文档（Markdown / HTML / PDF），构建大规模、高复杂度 RAG 评测语料库。

所有来源均为公开开源项目文档、官方技术手册与开放获取论文（arXiv），
抓取完成后生成 manifest.json 记录来源 URL、格式、字节大小与 SHA-256。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "backend/app/evaluation/datasets/crawled_docs"


@dataclass(frozen=True)
class SourceSpec:
    filename: str
    url: str
    category: str
    description: str


SOURCES: list[SourceSpec] = [
    # 1. Markdown：开源数据库 / 向量检索 / Web 框架 / 异步任务 / AI 编排核心技术文档
    SourceSpec(
        filename="pgvector-README.md",
        url="https://raw.githubusercontent.com/pgvector/pgvector/master/README.md",
        category="database",
        description="pgvector 官方完整文档（距离运算符、HNSW/IVFFlat 参数、iterative_scan、向量类型上限）",
    ),
    SourceSpec(
        filename="fastapi-zh-oauth2-jwt.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/tutorial/security/oauth2-jwt.md",
        category="backend",
        description="FastAPI 中文官方教程：OAuth2 密码流与 JWT 鉴权",
    ),
    SourceSpec(
        filename="fastapi-zh-async.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/async.md",
        category="backend",
        description="FastAPI 中文官方教程：并发与 async / await 原理",
    ),
    SourceSpec(
        filename="fastapi-zh-deployment-concepts.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/deployment/concepts.md",
        category="deployment",
        description="FastAPI 中文官方教程：生产部署核心概念（HTTPS、多进程、重启、内存、复制）",
    ),
    SourceSpec(
        filename="fastapi-zh-dependencies.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/tutorial/dependencies/index.md",
        category="backend",
        description="FastAPI 中文官方教程：依赖注入系统（Depends）原理与用法",
    ),
    SourceSpec(
        filename="fastapi-zh-bigger-apps.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/tutorial/bigger-applications.md",
        category="backend",
        description="FastAPI 中文官方教程：大型多文件应用与 APIRouter 组织",
    ),
    SourceSpec(
        filename="fastapi-zh-settings.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/advanced/settings.md",
        category="backend",
        description="FastAPI 中文官方教程：Pydantic Settings 环境变量配置与 lru_cache",
    ),
    SourceSpec(
        filename="fastapi-zh-middleware.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/tutorial/middleware.md",
        category="backend",
        description="FastAPI 中文官方教程：中间件执行顺序与请求耗时头",
    ),
    SourceSpec(
        filename="fastapi-zh-background-tasks.md",
        url="https://raw.githubusercontent.com/fastapi/fastapi/master/docs/zh/docs/tutorial/background-tasks.md",
        category="backend",
        description="FastAPI 中文官方教程：后台任务与 Celery 适用边界",
    ),
    SourceSpec(
        filename="redis-py-README.md",
        url="https://raw.githubusercontent.com/redis/redis-py/master/README.md",
        category="cache",
        description="redis-py 官方文档（连接池、Pipeline、Pub/Sub、异步与 Cluster）",
    ),
    SourceSpec(
        filename="celery-userguide-tasks.md",
        url="https://raw.githubusercontent.com/celery/celery/main/docs/userguide/tasks.rst",
        category="queue",
        description="Celery 官方任务指南（重试策略、acks_late、软/硬超时、幂等与状态）",
    ),
    SourceSpec(
        filename="celery-userguide-optimizing.md",
        url="https://raw.githubusercontent.com/celery/celery/main/docs/userguide/optimizing.rst",
        category="queue",
        description="Celery 官方调优指南（prefetch_multiplier、内存泄漏、broker 连接池）",
    ),
    SourceSpec(
        filename="langgraph-README.md",
        url="https://raw.githubusercontent.com/langchain-ai/langgraph/main/README.md",
        category="agent",
        description="LangGraph 官方文档（状态图、持久化、人机协同、流式执行）",
    ),
    # 2. HTML：PostgreSQL 16 官方长文档（含复杂表格、配置参数、全文检索与索引）
    SourceSpec(
        filename="postgresql16-indexes-types.html",
        url="https://www.postgresql.org/docs/16/indexes-types.html",
        category="database",
        description="PostgreSQL 16 官方 HTML 文档：索引类型详解（B-Tree/Hash/GiST/SP-GiST/GIN/BRIN）",
    ),
    SourceSpec(
        filename="postgresql16-textsearch-controls.html",
        url="https://www.postgresql.org/docs/16/textsearch-controls.html",
        category="database",
        description="PostgreSQL 16 官方 HTML 文档：全文检索控制（to_tsvector/plainto_tsquery/ts_rank/高亮）",
    ),
    SourceSpec(
        filename="postgresql16-mvcc-intro.html",
        url="https://www.postgresql.org/docs/16/transaction-iso.html",
        category="database",
        description="PostgreSQL 16 官方 HTML 文档：事务隔离级别（Read Committed / Repeatable Read / Serializable）",
    ),
    SourceSpec(
        filename="postgresql16-routine-vacuuming.html",
        url="https://www.postgresql.org/docs/16/routine-vacuuming.html",
        category="database",
        description="PostgreSQL 16 官方 HTML 文档：VACUUM、Autovacuum 与事务 ID 回卷防护",
    ),
    # 3. PDF：arXiv 开放获取 RAG / GraphRAG / HNSW 经典学术论文（多页、含表格与公式，验证 PDF 解析与金框高亮）
    SourceSpec(
        filename="arxiv-2005.11401-RAG.pdf",
        url="https://arxiv.org/pdf/2005.11401.pdf",
        category="paper",
        description="Lewis et al. (2020) Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
    ),
    SourceSpec(
        filename="arxiv-2404.16130-GraphRAG.pdf",
        url="https://arxiv.org/pdf/2404.16130.pdf",
        category="paper",
        description="Edge et al. (2024) From Local to Global: A Graph RAG Approach to Query-Focused Summarization",
    ),
    SourceSpec(
        filename="arxiv-2310.11511-SelfRAG.pdf",
        url="https://arxiv.org/pdf/2310.11511.pdf",
        category="paper",
        description="Asai et al. (2023) Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection",
    ),
]


def _clean_html(raw_html: str) -> str:
    """去掉导航/脚本等噪声，保留主文档内容，提升 Docling 解析质量与信噪比。"""
    import re

    # PostgreSQL 官方文档主内容位于 <div id="docContent"> 内
    match = re.search(
        r'<div[^>]+id="docContent"[^>]*>(.*)</div>\s*</div>\s*</div>\s*<!-- Footer -->',
        raw_html,
        flags=re.S | re.I,
    )
    body = match.group(1) if match else raw_html
    body = re.sub(r"<script\b[^>]*>.*?</script>", "", body, flags=re.S | re.I)
    body = re.sub(r"<style\b[^>]*>.*?</style>", "", body, flags=re.S | re.I)
    body = re.sub(r'<div class="navheader">.*?</div>', "", body, flags=re.S | re.I)
    body = re.sub(r'<div class="navfooter">.*?</div>', "", body, flags=re.S | re.I)
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{body}</body></html>"


def crawl(out_dir: Path, force: bool = False) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    headers = {
        "User-Agent": "RAG-KB-Benchmark-Corpus-Fetcher/1.0 (+https://github.com)",
        "Accept": "*/*",
    }
    records: list[dict] = []
    with httpx.Client(
        headers=headers, timeout=60.0, follow_redirects=True
    ) as client:
        for spec in SOURCES:
            target = out_dir / spec.filename
            if target.exists() and target.stat().st_size > 0 and not force:
                data = target.read_bytes()
                status = "cached"
            else:
                t0 = time.perf_counter()
                try:
                    res = client.get(spec.url)
                    res.raise_for_status()
                except Exception as exc:
                    print(f"[SKIP] {spec.filename}: {exc}", file=sys.stderr)
                    continue
                data = res.content
                if spec.filename.endswith(".html"):
                    text = data.decode("utf-8", errors="replace")
                    data = _clean_html(text).encode("utf-8")
                target.write_bytes(data)
                dt = time.perf_counter() - t0
                status = f"fetched ({dt:.1f}s)"
            sha = hashlib.sha256(data).hexdigest()
            rec = {
                **asdict(spec),
                "size_bytes": len(data),
                "sha256": sha,
                "status": status,
            }
            records.append(rec)
            print(
                f"[OK] {spec.filename:36s} {len(data) / 1024:8.1f} KB  {status}",
                flush=True,
            )

    manifest = {
        "total_files": len(records),
        "total_bytes": sum(r["size_bytes"] for r in records),
        "files": records,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n完成：共 {manifest['total_files']} 份文档，"
        f"总计 {manifest['total_bytes'] / 1024 / 1024:.2f} MB -> {out_dir}"
    )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="抓取公开技术文档扩充 RAG 评测语料")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--force", action="store_true", help="忽略本地缓存重新抓取")
    args = parser.parse_args()
    crawl(args.out, force=args.force)


if __name__ == "__main__":
    main()

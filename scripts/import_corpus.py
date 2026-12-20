"""批量导入评测语料到指定知识库（自动建库、读取 manifest 权限标签、配置实体别名、幂等去重）。"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx
from demo_env import credential

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / "backend/app/evaluation/datasets/enterprise_docs"

ENTERPRISE_ALIASES = [
    ("个保法", "个人信息保护法"),
    ("劳合法", "劳动合同法"),
    ("网安法", "网络安全法"),
    ("数安法", "数据安全法"),
    ("腾讯", "腾讯控股有限公司"),
    ("红级数据", "RED"),
    ("橙级数据", "ORANGE"),
]


def ensure_library(client: httpx.Client, name: str) -> int:
    libs = client.get("libraries").raise_for_status().json()
    for lib in libs:
        if lib["name"] == name and not lib.get("archived"):
            return int(lib["id"])
    created = client.post("libraries", json={"name": name}).raise_for_status().json()
    return int(created["id"])


def wait_ready(
    client: httpx.Client, doc_id: str, filename: str, timeout: int = 600
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        doc = client.get(f"documents/{doc_id}").raise_for_status().json()
        status = doc["status"]
        if status == "ready":
            return doc
        if status == "failed":
            raise RuntimeError(f"{filename} 入库失败: {doc.get('error_message')}")
        time.sleep(1.5)
    raise TimeoutError(f"{filename} 入库超时（>{timeout}s）")


def _load_tag_map(corpus_dir: Path) -> dict[str, list[str]]:
    manifest = corpus_dir / "manifest.json"
    if not manifest.exists():
        return {}
    data = json.loads(manifest.read_text(encoding="utf-8"))
    return {
        item["filename"]: list(item.get("permission_tags") or [])
        for item in data.get("files", [])
        if "filename" in item
    }


def _seed_aliases(client: httpx.Client) -> None:
    existing = {a["alias"] for a in client.get("ops/aliases").raise_for_status().json()}
    added = 0
    for alias, canonical in ENTERPRISE_ALIASES:
        if alias in existing:
            continue
        res = client.put("ops/aliases", json={"alias": alias, "canonical": canonical})
        if res.status_code == 200:
            added += 1
    if added:
        print(f"已配置 {added} 组企业实体别名映射", flush=True)


def import_corpus(
    corpus_dir: Path,
    base_url: str,
    username: str,
    password: str,
    library_name: str,
    limit: int | None,
    with_aliases: bool,
) -> int:
    files = sorted(
        p
        for p in corpus_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() in {".md", ".markdown", ".html", ".htm", ".pdf", ".docx"}
    )
    if limit is not None:
        files = files[:limit]
    if not files:
        raise SystemExit(f"目录中没有可导入的文档：{corpus_dir}")

    tag_map = _load_tag_map(corpus_dir)

    with httpx.Client(base_url=base_url, timeout=120.0, trust_env=False) as client:
        token = (
            client.post("auth/login", json={"username": username, "password": password})
            .raise_for_status()
            .json()["access_token"]
        )
        client.headers["Authorization"] = f"Bearer {token}"

        kb_id = ensure_library(client, library_name)
        client.headers["X-KB-ID"] = str(kb_id)
        print(
            f"目标知识库：{library_name} (id={kb_id})，待导入 {len(files)} 份文档",
            flush=True,
        )

        if with_aliases:
            _seed_aliases(client)

        existing = {
            d["name"]: d
            for d in client.get("documents", params={"page": 1, "page_size": 100})
            .raise_for_status()
            .json()["items"]
        }

        total_t0 = time.perf_counter()
        ready_count = 0
        for idx, path in enumerate(files, 1):
            prev = existing.get(path.name)
            if prev and prev["status"] == "ready":
                print(
                    f"[{idx:02d}/{len(files):02d}] [跳过] {path.name} (已就绪)",
                    flush=True,
                )
                ready_count += 1
                continue

            tags = tag_map.get(path.name, [])
            t0 = time.perf_counter()
            data = path.read_bytes()
            if prev and prev["status"] == "failed":
                doc = (
                    client.post(f"documents/{prev['id']}/retry")
                    .raise_for_status()
                    .json()
                )
            else:
                res = client.post(
                    "documents",
                    files={"file": (path.name, data)},
                    data={"permission_tags": json.dumps(tags, ensure_ascii=False)},
                )
                res.raise_for_status()
                doc = res.json()
            doc_id = doc["id"]
            if doc["status"] != "ready":
                wait_ready(client, doc_id, path.name)
            chunks_meta = (
                client.get(
                    f"documents/{doc_id}/chunks", params={"page": 1, "page_size": 1}
                )
                .raise_for_status()
                .json()
            )
            dt = time.perf_counter() - t0
            ready_count += 1
            tag_label = ",".join(tags) if tags else "公开"
            print(
                f"[{idx:02d}/{len(files):02d}] [就绪] {path.name:44s} "
                f"[{tag_label:14s}] {len(data) / 1024:7.1f} KB -> {chunks_meta['total']:4d} chunks ({dt:.1f}s)",
                flush=True,
            )

        overview = client.get("ops/overview").raise_for_status().json()
        total_dt = time.perf_counter() - total_t0
        print(
            f"\n导入完成（{total_dt:.1f}s）：{ready_count}/{len(files)} 份文档就绪，"
            f"知识库总计 {overview['docs']} 文档 / {overview['chunks']} 切片 / "
            f"{overview['entities']} 实体 / {overview['edges']} 关系 / {overview['wiki']} Wiki 主题",
            flush=True,
        )
        return kb_id


def main() -> None:
    parser = argparse.ArgumentParser(
        description="批量导入企业标准或技术语料到指定知识库"
    )
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    parser.add_argument("--base-url", default="http://127.0.0.1:8100/api/")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default=None)
    parser.add_argument("--library", default="企业标准评测知识库")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--no-aliases", action="store_true")
    args = parser.parse_args()
    try:
        import_corpus(
            args.dir,
            args.base_url,
            args.username,
            args.password or credential(),
            args.library,
            args.limit,
            with_aliases=not args.no_aliases,
        )
    except Exception as exc:
        print(f"导入失败：{exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()

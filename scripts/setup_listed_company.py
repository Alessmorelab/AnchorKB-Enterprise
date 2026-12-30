"""一键部署虚构上市公司「星图数科（688688.SH）」企业 AI 知识库工作台。

执行内容：
1. 将默认知识库（id=1）命名为「星图数科·企业全景知识库」，配置 12 组企业高频实体别名；
2. 创建模拟公司部门角色与演示成员账号（研发成员 dev_lin、财务专员 fin_chen），验证 RBAC 隔离；
3. 按编号导入 56 份「星图数科」原创公司文档（40-2026-09 组织调整通知排在 25-架构总览之后，
   产生真实单值冲突，自动在 Wiki 待审核生成红绿 Diff 提案）；
4. 导入 31 份法律法规，默认共 87 份。指定 --include-demo 可额外导入 8 份通用演示文档。
已经就绪的文档会跳过，知识库里已有前 40 份时只补后面新增的。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import httpx

ROOT = Path(__file__).resolve().parents[1]

LISTED_DIR = ROOT / "backend/app/evaluation/datasets/listed_company_docs"
ENTERPRISE_DIR = ROOT / "backend/app/evaluation/datasets/enterprise_docs"
DEMO_DIR = ROOT / "backend/app/evaluation/datasets/demo_docs"

ALIASES = [
    ("星图", "星图数科"),
    ("688688", "星图数科"),
    ("星穹网关", "星穹 API 网关"),
    ("天枢", "天枢订单中心"),
    ("凌霄", "凌霄清结算引擎"),
    ("玄武", "玄武风控平台"),
    ("磐石", "磐石数据中台"),
    ("RSU", "限制性股票"),
    ("个保法", "个人信息保护法"),
    ("劳合法", "劳动合同法"),
    ("网安法", "网络安全法"),
    ("数安法", "数据安全法"),
]

ROLES = [
    ("rd_member", "研发成员", ["rd"]),
    ("finance_staff", "财务专员", ["finance"]),
    ("hr_staff", "人事专员", ["hr"]),
    ("legal_security", "法务安全官", ["legal", "security"]),
    ("sales_delivery", "商务交付", ["sales"]),
]


async def rename_default_library() -> None:
    from sqlalchemy import update

    from app.db.models import Library
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        await session.execute(
            update(Library)
            .where(Library.id == 1)
            .values(name="星图数科·企业全景知识库")
        )
        await session.commit()
    print("已将默认知识库命名为：星图数科·企业全景知识库 (id=1)", flush=True)


def wait_ready(
    client: httpx.Client, doc_id: str, filename: str, timeout: int = 300
) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        doc = client.get(f"documents/{doc_id}").raise_for_status().json()
        if doc["status"] == "ready":
            return doc
        if doc["status"] == "failed":
            raise RuntimeError(f"{filename} 入库失败: {doc.get('error_message')}")
        time.sleep(0.8)
    raise TimeoutError(f"{filename} 入库超时")


def setup_roles_and_members(client: httpx.Client) -> None:
    from demo_env import credential

    existing_roles = {
        r["name"]: r for r in client.get("roles").raise_for_status().json()
    }
    for name, desc, tags in ROLES:
        if name not in existing_roles:
            res = client.post(
                "roles",
                json={"name": name, "description": desc, "permission_tags": tags},
            )
            if res.status_code in (200, 201):
                existing_roles[name] = res.json()

    existing_users = {
        u["username"]: u
        for u in client.get("users", params={"page": 1, "page_size": 100})
        .raise_for_status()
        .json()["items"]
    }
    demo_accounts = [
        (
            "dev_lin",
            credential("DEMO_DEV_PASSWORD"),
            "林致远（研发成员）",
            ["rd_member"],
        ),
        (
            "fin_chen",
            credential("DEMO_FIN_PASSWORD"),
            "陈思琪（财务专员）",
            ["finance_staff"],
        ),
    ]
    for username, pwd, display, role_names in demo_accounts:
        if username not in existing_users:
            role_ids = [
                existing_roles[rn]["id"] for rn in role_names if rn in existing_roles
            ]
            res = client.post(
                "users",
                json={
                    "username": username,
                    "password": pwd,
                    # 演示账号的密码保存在本机 .env.accounts，直接可用
                    "must_change_password": False,
                    "display_name": display,
                    "role_ids": role_ids,
                },
            )
            if res.status_code in (200, 201):
                print(f"已创建部门演示账号：{username} ({display})", flush=True)


def setup_aliases(client: httpx.Client) -> None:
    existing = {a["alias"] for a in client.get("ops/aliases").raise_for_status().json()}
    added = 0
    for alias, canonical in ALIASES:
        if alias in existing:
            continue
        res = client.put("ops/aliases", json={"alias": alias, "canonical": canonical})
        if res.status_code == 200:
            added += 1
    if added:
        print(f"已配置 {added} 组上市公司实体别名映射", flush=True)


def collect_documents(*, include_demo: bool = False) -> list[tuple[Path, list[str]]]:
    plan: list[tuple[Path, list[str]]] = []

    # 1. 56 份「星图数科」原创公司文档，按编号顺序导入（40 号晚于 25 号，触发 Wiki 待审冲突）
    listed_manifest = json.loads(
        (LISTED_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    for item in listed_manifest["files"]:
        plan.append(
            (LISTED_DIR / item["filename"], list(item.get("permission_tags") or []))
        )

    # 可选演示文档沿用原导入顺序和权限标签。
    if include_demo:
        demo_tags = {
            "信息安全规范.md": ["security"],
            "API接口文档-用户服务.md": ["rd"],
            "产品技术规格-A100.md": ["rd", "sales"],
            "产品技术规格-B200.md": ["rd", "sales"],
        }
        for p in sorted(DEMO_DIR.glob("*.md")):
            plan.append((p, demo_tags.get(p.name, [])))

    # 2. 31 部中国国家核心企业法律法规（Markdown 原文，补齐上市公司法务合规底线库）
    ent_manifest = json.loads(
        (ENTERPRISE_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    for item in ent_manifest["files"]:
        fn = item["filename"]
        if fn.startswith(("中华人民共和国", "国务院")):
            plan.append((ENTERPRISE_DIR / fn, list(item.get("permission_tags") or [])))

    return plan


def main() -> None:
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description="导入星图数科 56 份公司文档和 31 份法律法规，默认共 87 份。",
    )
    parser.add_argument(
        "--include-demo",
        action="store_true",
        help="额外导入 8 份通用演示文档，共 95 份。",
    )
    parser.add_argument(
        "--base-url", default="http://127.0.0.1:8100/api/", help="后端接口地址"
    )
    args = parser.parse_args()

    import httpx
    from demo_env import credential

    plan = collect_documents(include_demo=args.include_demo)
    sys.path.insert(0, str(ROOT / "backend"))
    # 确保脚本直接运行时能命中 rag_cloud 数据库
    if not os.environ.get("DATABASE_URL"):
        env_local = ROOT / ".env.local"
        if env_local.exists():
            for line in env_local.read_text().splitlines():
                if line.startswith("LOCAL_DB_PASSWORD="):
                    pwd = line.split("=", 1)[1].strip()
                    os.environ["DATABASE_URL"] = (
                        f"postgresql+asyncpg://rag:{pwd}@127.0.0.1:55432/rag_cloud"
                    )
    asyncio.run(rename_default_library())
    print(
        f"计划向「星图数科·企业全景知识库 (id=1)」导入 {len(plan)} 份文档", flush=True
    )

    with httpx.Client(base_url=args.base_url, timeout=120.0, trust_env=False) as client:
        tok = (
            client.post(
                "auth/login", json={"username": "admin", "password": credential()}
            )
            .raise_for_status()
            .json()["access_token"]
        )
        client.headers.update({"Authorization": f"Bearer {tok}", "X-KB-ID": "1"})

        setup_roles_and_members(client)
        setup_aliases(client)

        # 接口每页最多 100 份，文档较多时逐页取完，否则后面的会被当成缺失重复上传
        existing, page = {}, 1
        while True:
            batch = (
                client.get("documents", params={"page": page, "page_size": 100})
                .raise_for_status()
                .json()["items"]
            )
            existing.update({d["name"]: d for d in batch})
            if len(batch) < 100:
                break
            page += 1

        t_all = time.perf_counter()
        ok = 0
        for idx, (path, tags) in enumerate(plan, 1):
            prev = existing.get(path.name)
            if prev and prev["status"] == "ready":
                ok += 1
                continue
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
            if doc["status"] != "ready":
                wait_ready(client, doc["id"], path.name)
            ok += 1
            tag_str = ",".join(tags) if tags else "公开"
            print(
                f"[{idx:02d}/{len(plan):02d}] [就绪] {path.name:44s} [{tag_str:14s}] ({time.perf_counter() - t0:.1f}s)",
                flush=True,
            )

        ov = client.get("ops/overview").raise_for_status().json()
        pending = (
            client.get("knowledge/facts", params={"state": "pending", "page": 1})
            .raise_for_status()
            .json()["total"]
        )
        print(
            f"\n部署完成（{time.perf_counter() - t_all:.1f}s）：{ok}/{len(plan)} 份文档就绪\n"
            f"「星图数科·企业全景知识库」总资产：{ov['docs']} 份文档 | {ov['chunks']} 切片 | "
            f"{ov['entities']} 实体 | {ov['edges']} 关系 | {ov['wiki']} Wiki 主题 | 待审批冲突 {pending} 项",
            flush=True,
        )


if __name__ == "__main__":
    main()

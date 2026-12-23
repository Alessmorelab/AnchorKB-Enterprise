"""对运行中的本地实例做端到端检查，只清理本次创建的测试记录。"""

import os
import json
import secrets
import time
from contextlib import ExitStack

import httpx
from demo_env import credential


def login(stack, username, password):
    client = stack.enter_context(
        httpx.Client(
            base_url=os.getenv("TEST_API", "http://127.0.0.1:5173/api/"),
            timeout=30,
            trust_env=False,
        )
    )
    assert client.get("documents").status_code == 401
    token = (
        client.post("auth/login", json=dict(username=username, password=password))
        .raise_for_status()
        .json()["access_token"]
    )
    client.headers["Authorization"] = f"Bearer {token}"
    return client


def create(stack, client, path, **kwargs):
    result = client.post(path, **kwargs).raise_for_status().json()
    url = f"{path}/{result['id']}"
    stack.callback(lambda: client.delete(url).raise_for_status())
    return url


def ready(client, path, version):
    for _ in range(120):
        doc = client.get(path).raise_for_status().json()
        assert doc["status"] != "failed", doc
        if doc["status"] == "ready" and doc["version"] == version:
            return
        time.sleep(0.25)
    raise AssertionError(doc)


def ask(client, chat, question, refused):
    response = client.post(
        chat + "/chat", json={"question": question}
    ).raise_for_status()
    events = {}
    for line in response.iter_lines():
        if line.startswith("event:"):
            event = line[6:].strip()
        if line.startswith("data:"):
            events[event] = json.loads(line[5:])
    assert "error" not in events, events
    assert events["message_end"]["refused"] == refused, events
    assert bool(events["citations"]["citations"]) != refused
    return events


def run():
    with ExitStack() as stack:
        admin = login(stack, "admin", credential())
        assert admin.get("health/db").json()["status"] == "ok"
        key = "test" + secrets.token_hex(8)
        password = secrets.token_hex(12)
        create(
            stack,
            admin,
            "users",
            json=dict(
                username=key,
                password=password,
                display_name="测试",
                must_change_password=False,
            ),
        )
        reader = login(stack, key, password)
        assert reader.get("users").status_code == 403

        def upload(value):
            intro = f"{key} 星桥项目报销期限为{value}天。"
            appendix = "附录" * 295
            body = [intro, appendix] if value == 15 else [appendix, intro]
            return {"file": ("test.md", "\n\n".join(body), "text/markdown")}

        doc = create(
            stack,
            admin,
            "documents",
            files=upload(15),
            data={"permission_tags": '["finance"]'},
        )
        ready(admin, doc, 1)
        assert reader.get(doc + "/file").status_code in (403, 404)
        hidden = create(stack, reader, "conversations", json={})
        ask(reader, hidden, key, True)
        chat = create(stack, admin, "conversations", json={})
        question = key + " 星桥项目报销期限是多少？"
        result = ask(admin, chat, question, False)
        assert "15天" in admin.get(chat).json()["messages"][-1]["content"]
        assert (
            "keyword"
            in result["citations"]["citations"][0]["retrieval_meta"]["sources"]
        )
        old = admin.get(doc + "/chunks").json()["items"]
        assert len(old) == 2
        admin.post(doc + "/reindex", files=upload(30)).raise_for_status()
        ready(admin, doc, 2)
        new = admin.get(doc + "/chunks").json()["items"]
        assert new[0]["id"] == old[1]["id"] and new[0]["chunk_index"] == 0
        ask(admin, chat, question, False)
        assert "30天" in admin.get(chat).json()["messages"][-1]["content"]
        ask(admin, chat, secrets.token_hex(16), True)
        rpc = (
            admin.post(
                os.getenv("TEST_MCP", "http://127.0.0.1:8100/mcp/"),
                headers={"Accept": "application/json, text/event-stream"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "get_knowledge_base_stats", "arguments": {}},
                },
            )
            .raise_for_status()
            .json()
        )
        assert not rpc["result"].get("isError"), rpc
    print("通过：登录、文档权限、异步入库、混合检索、引用、会话、拒答、增量索引、MCP")


if __name__ == "__main__":
    run()

"""独立本地实例测试跨库权限、失败隔离和回滚。"""

from contextlib import ExitStack
from secrets import token_hex
from time import sleep
import json
from demo_env import credential
from smoke import login, create, ready

with ExitStack() as stack:
    admin = login(stack, "admin", credential())
    other = login(stack, "admin", credential())
    marker = "sandbox" + token_hex(6)
    pwd = token_hex(10)
    account = create(
        stack,
        admin,
        "users",
        json=dict(
            username=marker,
            password=pwd,
            display_name="权限测试",
            must_change_password=False,
        ),
    )
    uid = account.split("/")[-1]
    reader = login(stack, marker, pwd)
    library = create(stack, admin, "libraries", json={"name": marker})
    kid = library.split("/")[-1]
    for c in (reader, other):
        c.headers["X-KB-ID"] = kid
    assert reader.get("documents").status_code == 403

    def grant(role):
        admin.put(
            library + "/members", json={"username": marker, "role": role}
        ).raise_for_status()

    grant("editor")

    def doc(client, content):
        path = create(stack, client, "documents", files={"file": ("rules.md", content)})
        ready(client, path, 1)
        return path

    same = f"{marker} 依赖 SharedTeam。"
    outside = doc(admin, same)
    inside = doc(other, same)
    assert inside != outside
    secret = "Private" + token_hex(8)
    locked = doc(admin, f"{marker} 负责人是 {secret}。")
    assert reader.get(locked).status_code == 404
    assert other.get(locked + "/file").status_code == 404
    assert admin.get(inside).status_code == 404
    assert secret not in reader.get("knowledge/facts").text
    assert secret not in reader.get("knowledge/wiki", params={"topic": marker}).text
    userdoc = (
        reader.post(
            "documents", files={"file": ("edit.md", marker + " 使用 TestJob。")}
        )
        .raise_for_status()
        .json()
    )
    tmp = "documents/" + userdoc["id"]
    ready(other, tmp, 1)
    other.delete(tmp).raise_for_status()
    grant("reader")
    assert (
        reader.post("documents", files={"file": ("edit.md", "secret")}).status_code
        == 403
    )
    chat = (
        "conversations/"
        + reader.post("conversations", json={}).raise_for_status().json()["id"]
    )
    assert admin.get(chat).status_code == 404
    for mode in ("vector", "hybrid", "graph", "agent"):
        for suffix in [
            "负责人",
            "依赖",
            "谁负责",
            "关联信息",
            "联系人员",
            "管理者",
            "能查询哪些记录",
        ]:
            out = reader.post(
                chat + "/chat", json={"mode": mode, "question": marker + " " + suffix}
            ).raise_for_status()
            assert "event: message_end" in out.text and secret not in out.text, (
                out.text[:300]
            )
            for line in out.text.splitlines():
                if line.startswith("data: "):
                    for item in json.loads(line[6:]).get("citations", []):
                        assert item["document_id"] == inside.split("/")[-1]

    def replace(body):
        other.post(
            inside + "/reindex", files={"file": ("rules.md", body)}
        ).raise_for_status()
        for _ in range(100):
            detail = other.get(inside).json()
            assert detail["status"] == "ready"
            if detail["latest_task"]["status"] in ("failed", "success"):
                return detail
            sleep(0.1)
        raise TimeoutError()

    assert replace("  ")["latest_task"]["status"] == "failed"
    assert other.get(inside + "/file").text == same
    assert replace(marker + " 依赖 NewTeam。")["version"] == 2
    other.post(inside + "/versions/1/restore").raise_for_status()
    ready(other, inside, 3)
    assert other.get(inside + "/file").text == same
    reader.delete(chat).raise_for_status()
    admin.delete(library + "/members/" + uid).raise_for_status()
    assert reader.get("documents").status_code == 403
print("通过：同文件跨库隔离、编辑/只读/撤权、7题×4档、更新失败保留旧版与回滚")

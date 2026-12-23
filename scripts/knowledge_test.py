"""本地验收，使用临时文档验证图路径、Wiki 审核和 PDF 原页坐标。"""

import io
import base64
from contextlib import ExitStack
from secrets import token_hex

from reportlab.pdfgen.canvas import Canvas
from PIL import Image
from demo_env import credential
from smoke import ask, create, login, ready


def pdf_bytes(subject, page):
    out = io.BytesIO()
    c = Canvas(out, pagesize=(600, 800))
    for n in range(1, 4):
        if n == page:
            c.drawString(90, 600, subject + " is owned by Aurora")
        else:
            c.drawString(100, 300, f"Section {n}")
        c.showPage()
    c.save()
    return out.getvalue()


with ExitStack() as stack:
    admin = login(stack, "admin", credential())
    key = "Atlas" + token_hex(4)
    node = "Orion" + token_hex(4)
    pwd = token_hex(12)
    create(
        stack,
        admin,
        "users",
        json=dict(
            username=key,
            password=pwd,
            display_name="图谱验收",
            must_change_password=False,
        ),
    )
    user = login(stack, key, pwd)

    def upload(name, content, private=False):
        url = create(
            stack,
            admin,
            "documents",
            files={"file": (name, content)},
            data={"permission_tags": '["ops"]' if private else "[]"},
        )
        ready(admin, url, 1)
        return url

    def rows(client, topic, state="active"):
        return (
            client.get("knowledge/facts", params=dict(topic=topic, state=state))
            .raise_for_status()
            .json()["items"]
        )

    def decision(client, f, action):
        return client.post(
            f"knowledge/facts/{f['id']}/review",
            json=dict(revision=f["revision"], action=action),
        )

    upload("graph.md", f"{key} 依赖 {node}。")
    doc = upload("resolver.pdf", pdf_bytes(node, 2), True)
    f = next(r for r in rows(admin, node) if r["subject"] == node)
    assert f["target"] == "Aurora", f
    assert not any(r["target"] == "Aurora" for r in rows(user, node, "all"))
    evidence = doc + "/chunks/" + f["chunk_id"] + "/evidence"
    assert user.get(evidence).status_code == 404
    result = admin.get(evidence).raise_for_status().json()
    assert result["page"] == 2 and result["boxes"]
    left, t, r, b = result["boxes"][0]
    assert 0.14 < left < 0.17 and 0.22 < t < 0.26, result["boxes"]
    pic = Image.open(io.BytesIO(base64.b64decode(result["image"]))).convert("L")
    assert (
        pic.crop(
            (left * pic.width, t * pic.height, r * pic.width, b * pic.height)
        ).getextrema()[0]
        < 100
    )

    def summary(client):
        return (
            client.get("knowledge/wiki", params={"topic": node})
            .raise_for_status()
            .json()
        )

    assert "Aurora" in str(summary(admin))
    assert "Aurora" not in str(summary(user))
    question = key + " 依赖的服务负责人是谁？"

    def citations(client):
        chat = create(stack, client, "conversations", json={})
        return ask(client, chat, question, client is user)["citations"]["citations"]

    hits = citations(admin)
    assert len([c for c in hits if c["retrieval_meta"].get("graph_hops") == 2]) == 2, (
        hits
    )
    assert "Aurora" not in str(citations(user))
    admin.post(
        doc + "/reindex", files={"file": ("resolver.pdf", pdf_bytes(node, 3))}
    ).raise_for_status()
    ready(admin, doc, 2)
    assert admin.get(evidence).json()["page"] == 3

    def retag(tags):
        admin.patch(
            doc + "/permission-tags", json={"permission_tags": tags}
        ).raise_for_status()

    retag([])
    user_chat = create(stack, user, "conversations", json={})
    ask(user, user_chat, question, False)
    assert "Aurora" in user.get(user_chat).text
    retag(["ops"])
    assert "Aurora" not in user.get(user_chat).text
    assert "Aurora" not in str(summary(user))
    upload("notice.md", f"{node} 负责人是 Nova。", True)
    pending = rows(admin, node, "pending")[0]
    assert decision(user, pending, "accept").status_code == 403
    decision(admin, pending, "accept").raise_for_status()
    assert decision(admin, pending, "accept").status_code == 409
    assert any(v["target"] == "Nova" for v in rows(admin, node))
    assert "Nova" in str(summary(admin)) and "Aurora" not in str(summary(admin))
    assert "Aurora" not in str(citations(admin))
    archived = rows(admin, node, "archived")[0]
    decision(admin, archived, "restore").raise_for_status()
    assert any(v["target"] == "Aurora" for v in rows(admin, node))
    admin.post(
        doc + "/reindex",
        files={"file": ("resolver.pdf", pdf_bytes("Different" + token_hex(5), 3))},
    ).raise_for_status()
    ready(admin, doc, 3)
    assert admin.get(evidence).status_code == 404
    assert all(v["id"] != f["id"] for v in rows(admin, node, "all"))
    topic = "Team" + token_hex(4)
    upload("now.md", f"2026-09-01 起，{topic}由云杉团队维护。")
    upload("before.md", f"2026-07-01 起，{topic}由柳树团队维护。")
    upload("later.md", f"2026-12-01 起，{topic}由南山团队维护。")
    assert rows(admin, topic, "archived")[0]["target"] == "柳树团队"
    decision(admin, rows(admin, topic, "pending")[0], "reject").raise_for_status()
    assert rows(admin, topic, "rejected")[0]["target"] == "南山团队"
    assert rows(admin, topic)[0]["target"] == "云杉团队"
print("通过：双跳图谱、权限、Wiki 冲突与版本回退、并发检查、PDF 框选、换页及引用失效")

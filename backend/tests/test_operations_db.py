"""账号安全、操作日志、API 密钥、反馈、用量与清理。通过真实接口和数据库验证。"""

import csv
import io
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select

from app.api import deps
from app.api.routes import admin as admin_routes
from app.core import rate_limiter
from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.db.models import (
    ApiKey,
    AuditLog,
    Conversation,
    Message,
    QueryTrace,
    Role,
    User,
)
from app.db.session import get_session
from app.main import create_app
from app.services import retention, system_status
from tests.conftest import needs_db, needs_redis

pytestmark = [needs_db, needs_redis, pytest.mark.asyncio]
PASSWORD = "correct-horse-battery"
HASHED = hash_password(PASSWORD)


@pytest_asyncio.fixture
async def api(db, redis, monkeypatch):
    """每个用例使用独立的管理员与来源地址，互不影响限流计数。"""
    monkeypatch.setattr(settings, "jwt_secret", "test-secret-" + "x" * 40)
    app = create_app()

    async def session():
        async with db() as s:
            yield s

    app.dependency_overrides[get_session] = session
    monkeypatch.setattr(admin_routes, "AsyncSessionLocal", db)
    monkeypatch.setattr(retention, "AsyncSessionLocal", db)
    async with db() as s:
        role = await s.scalar(select(Role).where(Role.name == "admin"))
        if role is None:
            role = Role(name="admin", description="", permission_tags=["*"])
            s.add(role)
        # 其他用例留下的管理员会让“最后一个管理员”的判断失真
        for old in await s.scalars(select(User).where(User.username.like("t-%"))):
            await s.delete(old)
        await s.flush()
        boss = User(
            username=f"t-{uuid4().hex[:10]}",
            password_hash=HASHED,
            display_name="管理员",
            roles=[role],
        )
        s.add(boss)
        await s.commit()
    from app.core.scope import base_id

    transport = httpx.ASGITransport(app=app, client=(uuid4().hex, 1))
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://test",
        headers={"X-KB-ID": str(base_id.get())},
    ) as client:

        async def call(method, path, *, token=None, expect=200, **kwargs):
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            response = await client.request(
                method, f"/api{path}", headers=headers, **kwargs
            )
            assert response.status_code == expect, response.text
            return response.json() if response.content else None

        async def login(user, password=PASSWORD, expect=200):
            data = await call(
                "POST",
                "/auth/login",
                expect=expect,
                json={"username": user, "password": password},
            )
            return data.get("access_token")

        yield SimpleNamespace(
            app=app,
            client=client,
            call=call,
            login=login,
            boss=boss,
            token=await login(boss.username),
            sessions=db,
            role=role,
        )
    async with db() as s:
        await s.execute(delete(User).where(User.username.like("t-%")))
        await s.commit()


async def _actions(api, **filters):
    page = await api.call(
        "GET", "/admin/audit", token=api.token, params={"page_size": 100, **filters}
    )
    return [i for i in page["items"] if i["actor_name"].startswith("t-")]


async def _make_user(api, **extra):
    name = f"t-{uuid4().hex[:10]}"
    user = await api.call(
        "POST",
        "/users",
        token=api.token,
        expect=201,
        json={"username": name, "password": PASSWORD, "display_name": "员工", **extra},
    )
    return name, user["id"]


async def test_first_login_must_change_password(api):
    name, _ = await _make_user(api)
    token = await api.login(name)
    # 改密前只能看到自己的身份，其余接口一律拒绝
    assert (await api.call("GET", "/auth/me", token=token))["user"][
        "must_change_password"
    ]
    denied = await api.call("GET", "/conversations", token=token, expect=403)
    assert denied["code"] == "password_change_required"
    await api.call(
        "POST", "/account/keys", token=token, expect=403, json={"name": "偷跑"}
    )

    async def change(current, new, expect=200):
        return await api.call(
            "POST",
            "/account/password",
            token=token,
            expect=expect,
            json={"current_password": current, "new_password": new},
        )

    await change("wrong-password-x", "another-long-password", 400)
    await change(PASSWORD, PASSWORD, 400)
    await change(PASSWORD, "aaaaaaaaaaaaaaaa", 400)
    fresh = (await change(PASSWORD, "another-long-password"))["access_token"]
    # 旧令牌立即失效，新令牌可用
    await api.call("GET", "/auth/me", token=token, expect=401)
    opened = await api.client.get(
        "/api/conversations",
        headers={"Authorization": f"Bearer {fresh}", "X-KB-ID": "1"},
    )
    assert opened.status_code == 200
    await api.login(name, expect=401)
    await api.login(name, "another-long-password")


async def test_tokens_issued_before_upgrade_still_work(api):
    import jwt

    legacy = jwt.encode(
        {"sub": str(api.boss.id), "exp": datetime.now(UTC) + timedelta(hours=1)},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    await api.call("GET", "/auth/me", token=legacy)
    fresh = (await api.call("POST", "/account/sessions/revoke", token=api.token))[
        "access_token"
    ]
    for old in (legacy, api.token, create_access_token(str(api.boss.id), 0)):
        await api.call("GET", "/auth/me", token=old, expect=401)
    await api.call("GET", "/auth/me", token=fresh)


async def test_api_key_lifecycle(api):
    created = await api.call(
        "POST",
        "/account/keys",
        token=api.token,
        expect=201,
        json={"name": "知识助手", "expires_in_days": 30},
    )
    key = created["token"]
    assert key.startswith("akb_")
    listed = await api.call("GET", "/account/keys", token=api.token)
    assert "token" not in listed[0] and listed[0]["prefix"] == key[:10]
    async with api.sessions() as s:
        stored = await s.scalar(select(ApiKey).where(ApiKey.user_id == api.boss.id))
        assert key not in (stored.key_hash, stored.name, stored.prefix)

    await api.call("GET", "/documents", token=key)
    # 密钥不能用来接管账号或管理系统，即使属于管理员
    for method, path, body in (
        ("GET", "/account/keys", None),
        ("POST", "/account/keys", {"name": "再造一个"}),
        ("POST", "/account/sessions/revoke", None),
        ("GET", "/users", None),
        ("GET", "/admin/audit", None),
    ):
        await api.call(method, path, token=key, expect=403, json=body)

    async with api.sessions() as s:
        row = await s.get(ApiKey, stored.id)
        assert row.last_used_at is not None
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await s.commit()
    await api.call("GET", "/documents", token=key, expect=401)
    await api.call(
        "DELETE", f"/account/keys/{stored.id}", token=api.token, expect=204
    )
    assert await api.call("GET", "/account/keys", token=api.token) == []


async def test_last_admin_is_protected(api):
    boss = api.boss.id
    async with api.sessions() as s:
        others = await s.scalar(
            select(func.count(User.id)).where(
                User.roles.any(Role.name == "admin"),
                User.status == "active",
                User.id != boss,
            )
        )
    assert others == 0
    path = f"/users/{boss}"
    for method, url, body in (
        ("PATCH", path, {"status": "disabled"}),
        ("PUT", f"{path}/roles", {"role_ids": []}),
        ("DELETE", path, None),
    ):
        await api.call(method, url, token=api.token, expect=400, json=body)
    await api.call(
        "PATCH",
        f"/roles/{api.role.id}",
        token=api.token,
        expect=400,
        json={"permission_tags": ["public"]},
    )

    name, second = await _make_user(
        api, role_ids=[str(api.role.id)], must_change_password=False
    )
    other = await api.login(name)
    await api.call("PUT", f"{path}/roles", token=other, json={"role_ids": []})
    # 现在 second 成为唯一管理员，同样受保护
    await api.call(
        "PUT", f"/users/{second}/roles", token=other, expect=400, json={"role_ids": []}
    )


async def test_reset_revokes_sessions_and_keys(api):
    name, uid = await _make_user(api, must_change_password=False)
    token = await api.login(name)
    key = (
        await api.call(
            "POST", "/account/keys", token=token, expect=201, json={"name": "k"}
        )
    )["token"]
    await api.call(
        "PATCH",
        f"/users/{uid}",
        token=api.token,
        json={"password": "issued-by-admin-01"},
    )
    await api.call("GET", "/auth/me", token=token, expect=401)
    await api.call("GET", "/documents", token=key, expect=401)
    me = await api.call(
        "GET", "/auth/me", token=await api.login(name, "issued-by-admin-01")
    )
    assert me["user"]["must_change_password"] is True


async def test_audit_trail(api):
    name, uid = await _make_user(api, display_name="=cmd()")
    await api.call(
        "PATCH", f"/users/{uid}", token=api.token, json={"status": "disabled"}
    )
    await api.login(name, expect=401)
    # 失败的操作不留下“已完成”的记录
    await api.call(
        "POST",
        "/users",
        token=api.token,
        expect=409,
        json={"username": name, "password": PASSWORD, "display_name": "x"},
    )
    rows = await _actions(api, q=name)
    assert [r["action"] for r in rows] == [
        "auth.login_failed",
        "user.disable",
        "user.create",
    ]
    assert rows[1]["actor_name"] == api.boss.username
    assert rows[0]["detail"]["reason"] == "账号已停用"
    assert all(r["ip"] for r in rows)
    assert PASSWORD not in str(rows)
    assert {r["action"] for r in await _actions(api, action="user", q=name)} == {
        "user.disable",
        "user.create",
    }

    # 以 = 开头的内容不能被表格软件当作公式执行
    async with api.sessions() as s:
        s.add(AuditLog(actor_name="=HYPERLINK(1)", action="auth.login", detail={}))
        await s.commit()
    response = await api.client.get(
        "/api/admin/audit/export", headers={"Authorization": f"Bearer {api.token}"}
    )
    assert response.text.startswith("\ufeff时间")
    cells = [r[1] for r in csv.reader(io.StringIO(response.text[1:]))]
    assert "'=HYPERLINK(1)" in cells and "=HYPERLINK(1)" not in cells

    plain, _ = await _make_user(api, must_change_password=False)
    await api.call(
        "GET", "/admin/audit", token=await api.login(plain), expect=403
    )


async def _conversation(api, *, question="会议室能约多久？"):
    async with api.sessions() as s:
        conversation = Conversation(title="新对话", user_id=api.boss.id)
        s.add(conversation)
        await s.flush()
        start = datetime.now(UTC) - timedelta(minutes=5)
        rows = [
            Message(
                conversation_id=conversation.id,
                role=role,
                content=text,
                extra_metadata={},
                created_at=start + timedelta(seconds=i),
            )
            for i, (role, text) in enumerate(
                [
                    ("user", question),
                    ("assistant", "最长两小时"),
                    ("user", "后来的问题"),
                    ("assistant", "后来的回答"),
                ]
            )
        ]
        s.add_all(rows)
        await s.commit()
        return conversation.id, [r.id for r in rows]


async def test_feedback_flow(api):
    cid, messages = await _conversation(api)
    path = f"/conversations/{cid}/messages/{messages[1]}/feedback"
    for body in (
        {"rating": "up"},
        {"rating": "down", "reason": "incomplete", "comment": "没说审批人"},
    ):
        await api.call("PUT", path, token=api.token, expect=204, json=body)
    detail = await api.call("GET", f"/conversations/{cid}", token=api.token)
    assert [m["feedback"] for m in detail["messages"]] == [None, "down", None, None]

    page = await api.call(
        "GET", "/admin/feedback", token=api.token, params={"resolved": False}
    )
    [item] = page["items"]
    assert (item["question"], item["answer"]) == ("会议室能约多久？", "最长两小时")
    assert item["comment"] == "没说审批人"
    await api.call(
        "PATCH",
        f"/admin/feedback/{messages[1]}",
        token=api.token,
        expect=204,
        json={"resolved": True},
    )
    page = await api.call(
        "GET", "/admin/feedback", token=api.token, params={"resolved": False}
    )
    assert page["total"] == 0

    # 只能评价自己的回答，不能评价提问
    question = f"/conversations/{cid}/messages/{messages[0]}/feedback"
    await api.call("PUT", question, token=api.token, expect=404, json={"rating": "up"})
    name, uid = await _make_user(api, must_change_password=False)
    from app.core.scope import base_id

    await api.call(
        "PUT",
        f"/libraries/{base_id.get()}/members",
        token=api.token,
        json={"username": name, "role": "reader"},
    )
    stranger = await api.login(name)
    await api.call("PUT", path, token=stranger, expect=404, json={"rating": "up"})
    await api.call("PUT", path, token=api.token, expect=204, json={"rating": None})
    assert (await api.call("GET", "/admin/feedback", token=api.token))["total"] == 0


async def test_conversation_search_and_rename(api):
    cid, _ = await _conversation(api, question="100%报销的条件")
    await _conversation(api, question="别的问题")

    async def search(q):
        page = await api.call(
            "GET", "/conversations", token=api.token, params={"q": q}
        )
        return [i["id"] for i in page["items"]]

    assert await search("报销") == [str(cid)]
    # 通配符按普通字符匹配
    assert await search("100%报") == [str(cid)]
    assert await search("%") == [str(cid)]
    # 回答内容不参与搜索
    assert await search("两小时") == []
    before = await api.call("GET", f"/conversations/{cid}", token=api.token)
    await api.call(
        "PATCH",
        f"/conversations/{cid}",
        token=api.token,
        json={"title": "  差旅  报销 "},
    )
    after = await api.call("GET", f"/conversations/{cid}", token=api.token)
    assert after["conversation"]["title"] == "差旅 报销"
    assert after["conversation"]["updated_at"] == before["conversation"]["updated_at"]
    await api.call(
        "PATCH",
        f"/conversations/{cid}",
        token=api.token,
        expect=400,
        json={"title": "   "},
    )


def _trace(user, **extra):
    payload = dict(
        question="q",
        mode="hybrid",
        stages=[],
        input=100,
        output=20,
        cache=False,
        refused=False,
        status="ok",
        latency=1000,
        cost=0.01,
    )
    return QueryTrace(user_id=user, payload={**payload, **extra})


async def test_usage_is_not_truncated(api):
    async with api.sessions() as s:
        s.add_all([_trace(api.boss.id) for _ in range(1200)])
        s.add_all(
            [
                _trace(api.boss.id, refused=True, latency=5000),
                _trace(api.boss.id, status="error", latency=90000),
                _trace(uuid4(), cache=True, mode="agent"),
            ]
        )
        old = _trace(api.boss.id)
        old.created_at = datetime.now(UTC) - timedelta(days=40)
        s.add(old)
        await s.commit()
    data = await api.call("GET", "/admin/usage", token=api.token, params={"days": 30})
    assert (data["requests"], data["completed"], data["failures"]) == (1203, 1202, 1)
    assert (data["refused"], data["cache"]) == (1, 1)
    assert data["tokens"] == 1203 * 120
    assert data["costs"] == pytest.approx(12.03)
    # 失败的请求不计入耗时
    assert data["p95"] == 1000
    assert len(data["daily"]) == 30 and sum(d["count"] for d in data["daily"]) == 1203
    assert [u["questions"] for u in data["users"]] == [1202, 1]
    assert data["users"][1]["display_name"] == "已删除的用户"
    # 失败的 90 秒同样不计入各方式的平均耗时
    assert data["modes"] == [
        {"mode": "hybrid", "count": 1202, "latency": 1003},
        {"mode": "agent", "count": 1, "latency": 1000},
    ]
    overview = await api.call("GET", "/ops/overview", token=api.token)
    assert overview["requests"] == 1203
    assert overview["modes"] == {"hybrid": 1202, "agent": 1}
    assert len(overview["rows"]) == 40


async def test_daily_question_limit(api, monkeypatch):
    monkeypatch.setattr(settings, "daily_question_limit", 2)
    user = uuid4()
    for _ in range(2):
        await rate_limiter.spend_daily_question(user)
    for _ in range(3):
        with pytest.raises(rate_limiter.QuotaExceededError, match="2 次"):
            await rate_limiter.spend_daily_question(user)
    # 被拒绝的提问不计数
    assert await rate_limiter.daily_questions_used(user) == 2
    # 提高上限后立即可用
    monkeypatch.setattr(settings, "daily_question_limit", 3)
    await rate_limiter.spend_daily_question(user)
    quota = await api.call("GET", "/account/quota", token=api.token)
    assert quota == {"daily_limit": 3, "used": 0}


async def test_retention_removes_only_expired(api, monkeypatch):
    async with api.sessions() as s:
        old, new = _trace(api.boss.id), _trace(api.boss.id)
        old.created_at = datetime.now(UTC) - timedelta(days=31)
        s.add_all([old, new])
        await s.commit()
    await retention.purge_expired()  # 默认不清理
    async with api.sessions() as s:
        assert await s.get(QueryTrace, old.id)
    monkeypatch.setattr(settings, "trace_retention_days", 30)
    monkeypatch.setattr(retention, "_BATCH", 1)
    assert (await retention.purge_expired())["traces"] >= 1
    async with api.sessions() as s:
        assert await s.get(QueryTrace, old.id) is None
        assert await s.get(QueryTrace, new.id)


async def test_request_id_metrics_and_status(api, monkeypatch):
    response = await api.client.get("/api/health", headers={"X-Request-ID": "abc-12345"})
    assert response.headers["x-request-id"] == "abc-12345"
    # 含换行或过长的编号会污染日志，改用自动生成的
    response = await api.client.get("/api/health", headers={"X-Request-ID": "a b"})
    assert len(response.headers["x-request-id"]) == 16
    metrics = (await api.client.get("/metrics")).text
    assert 'route="/api/health"' in metrics and "ragkb_questions_total" in metrics

    async def no_worker():
        raise RuntimeError("secret-host refused")

    monkeypatch.setattr(system_status, "worker_ok", no_worker)
    status = await api.call("GET", "/admin/status", token=api.token)
    states = {c["name"]: c["state"] for c in status["components"]}
    assert states["数据库"] == states["Redis"] == "ok"
    assert states["文档处理"] == "error" and "secret-host" not in str(status)
    assert {c["name"] for c in status["checks"] if not c["ok"]} >= {"HTTPS", "备用管理员"}
    await api.call("GET", "/health/ready")

    async def down(_):
        raise ConnectionError

    monkeypatch.setattr(system_status, "_database_ready", down)
    await api.call("GET", "/health/ready", expect=503)


async def test_unhandled_error_returns_request_id(api):
    @api.app.get("/api/boom")
    async def boom():
        raise RuntimeError("internal detail")

    transport = httpx.ASGITransport(app=api.app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
        response = await client.get("/api/boom")
    body = response.json()
    assert response.status_code == 500 and "internal detail" not in response.text
    assert body["request_id"] == response.headers["x-request-id"] in body["message"]


async def test_get_current_user_dependency_order():
    """待改密的用户不应先看到知识库权限错误。"""
    user = SimpleNamespace(must_change_password=True)
    with pytest.raises(deps.PasswordChangeRequiredError):
        await deps.get_current_user(None, user, 1)

"""操作日志。

record 只把记录加入当前会话，由业务代码随改动一起提交：操作失败时不会留下
“已完成”的记录，操作成功时也不会漏记。
"""

import csv
import io
from collections.abc import AsyncIterator
from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.scope import actor, base_id, client_ip, credential
from app.db.models import AuditLog

# 页面、导出文件共用的名称。新增操作时在这里登记，否则 record 会报错
ACTIONS: dict[str, str] = {
    "chat.blocked": "问答操作拦截",
    "auth.login": "登录",
    "auth.login_failed": "登录失败",
    "auth.password_change": "修改密码",
    "auth.sessions_revoke": "退出全部设备",
    "api_key.create": "创建 API 密钥",
    "api_key.revoke": "撤销 API 密钥",
    "user.create": "新建用户",
    "user.update": "修改用户",
    "user.disable": "停用用户",
    "user.enable": "启用用户",
    "user.password_reset": "重置用户密码",
    "user.roles": "调整用户角色",
    "user.delete": "删除用户",
    "role.create": "新建角色",
    "role.update": "修改角色",
    "role.delete": "删除角色",
    "library.create": "新建知识库",
    "library.archive": "归档知识库",
    "library.restore": "恢复知识库",
    "library.member": "调整知识库成员",
    "library.member_remove": "移除知识库成员",
    "document.upload": "上传文档",
    "document.reindex": "上传新版本",
    "document.restore": "恢复历史版本",
    "document.retry": "重试处理文档",
    "document.tags": "修改文档可见范围",
    "document.delete": "删除文档",
    "document.download": "下载原文件",
    "chunk.update": "编辑片段",
    "chunk.delete": "删除片段",
    "fact.review": "审核词条",
    "alias.bind": "合并实体名称",
    "alias.unlink": "取消实体合并",
    "feedback.resolve": "处理回答反馈",
    "audit.export": "导出操作日志",
}


def record(
    session: AsyncSession,
    action: str,
    *,
    target_id: object = None,
    target_name: str | None = None,
    library_id: int | None = None,
    as_user=None,
    actor_name: str | None = None,
    **detail,
) -> None:
    if action not in ACTIONS:
        raise ValueError(f"未登记的操作：{action}")
    user = as_user or actor.get()
    if credential.get() == "key":
        detail["via"] = "api_key"
    scoped = action.split(".")[0] in ("document", "chunk", "fact", "alias", "feedback")
    session.add(
        AuditLog(
            actor_id=user.id if user else None,
            actor_name=(actor_name or (user.username if user else "系统"))[:128],
            action=action,
            target_id=str(target_id) if target_id is not None else None,
            target_name=target_name[:512] if target_name else None,
            library_id=library_id or (base_id.get() if scoped else None),
            ip=client_ip.get(),
            detail=detail,
        )
    )


def _filtered(
    *,
    action: str | None,
    actor_id: UUID | None,
    query: str | None,
    since: datetime | None,
    until: datetime | None,
) -> Select:
    stmt = select(AuditLog)
    if action:
        # 传 “user” 匹配该类全部操作，传 “user.create” 只匹配一种
        stmt = stmt.where(
            AuditLog.action == action
            if "." in action
            else AuditLog.action.startswith(f"{action}.", autoescape=True)
        )
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if query:
        stmt = stmt.where(
            or_(
                AuditLog.actor_name.icontains(query, autoescape=True),
                AuditLog.target_name.icontains(query, autoescape=True),
            )
        )
    if since:
        stmt = stmt.where(AuditLog.created_at >= since)
    if until:
        stmt = stmt.where(AuditLog.created_at < until)
    return stmt


async def page(
    session: AsyncSession, *, page: int, page_size: int, **filters
) -> tuple[list[AuditLog], int]:
    stmt = _filtered(**filters)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await session.scalars(
        stmt.order_by(AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows), int(total or 0)


def _cell(value: object) -> str:
    """以这些字符开头的内容会被表格软件当作公式执行，前面加单引号。"""
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


async def export_csv(session: AsyncSession, **filters) -> AsyncIterator[str]:
    """逐批输出，日志再多也不会一次性读入内存。"""
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    def flush() -> str:
        text = buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
        return text

    # 带 BOM，Excel 才能正确识别中文
    buffer.write("\ufeff")
    writer.writerow(["时间", "操作人", "操作", "对象", "对象编号", "来源地址", "详情"])
    yield flush()
    stream = await session.stream_scalars(
        _filtered(**filters)
        .order_by(AuditLog.id.desc())
        .execution_options(yield_per=500)
    )
    async for rows in stream.partitions():
        for row in rows:
            writer.writerow(
                map(
                    _cell,
                    (
                        row.created_at.isoformat(timespec="seconds"),
                        row.actor_name,
                        ACTIONS.get(row.action, row.action),
                        row.target_name,
                        row.target_id,
                        row.ip,
                        "；".join(f"{k}={v}" for k, v in row.detail.items()),
                    ),
                )
            )
        yield flush()

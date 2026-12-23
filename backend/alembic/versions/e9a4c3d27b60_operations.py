"""账号安全、操作日志、API 密钥与回答反馈。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "e9a4c3d27b60"
down_revision = "c7e1a90d4f26"
branch_labels = None
depends_on = None


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        nullable=False,
    )


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer, server_default="0", nullable=False),
    )
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean,
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True)))

    # 不设外键：用户或知识库删除后，日志仍须完整保留
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        _created_at(),
        sa.Column("actor_id", pg.UUID(as_uuid=True)),
        sa.Column("actor_name", sa.String(128), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("target_id", sa.String(64)),
        sa.Column("target_name", sa.String(512)),
        sa.Column("library_id", sa.Integer),
        sa.Column("ip", sa.String(64)),
        sa.Column("detail", pg.JSONB, server_default="{}", nullable=False),
    )
    op.create_index("ix_audit_time", "audit_logs", [sa.text("created_at DESC")])
    op.create_index(
        "ix_audit_action", "audit_logs", ["action", sa.text("created_at DESC")]
    )
    op.create_index(
        "ix_audit_actor", "audit_logs", ["actor_id", sa.text("created_at DESC")]
    )

    op.create_table(
        "api_keys",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        _created_at(),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
    )

    op.create_table(
        "message_feedback",
        sa.Column(
            "message_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        _created_at(),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "library_id",
            sa.Integer,
            sa.ForeignKey("libraries.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rating", sa.String(8), nullable=False),
        sa.Column("reason", sa.String(32)),
        sa.Column("comment", sa.String(500)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_feedback_library",
        "message_feedback",
        ["library_id", sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_table("message_feedback")
    op.drop_table("api_keys")
    op.drop_table("audit_logs")
    for column in ("last_login_at", "must_change_password", "token_version"):
        op.drop_column("users", column)

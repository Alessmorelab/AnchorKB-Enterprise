"""Ingestion task heartbeat for stale task recovery."""

from alembic import op
import sqlalchemy as sa

revision = "c7e1a90d4f26"
down_revision = "b2657cb8cd09"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ingestion_tasks",
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("ingestion_tasks", "heartbeat_at")

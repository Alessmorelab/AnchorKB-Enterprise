"""以原始切片为来源的图谱和 Wiki。"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "ae5010803aca"
down_revision = "971e54efb407"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "knowledge_facts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "chunk_id",
            sa.Uuid(),
            sa.ForeignKey("document_chunks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("subject", sa.String(100), nullable=False),
        sa.Column("relation", sa.String(48), nullable=False),
        sa.Column("target", sa.String(150), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("effective", sa.String(10)),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("history", JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    for col in ("chunk_id", "subject", "target", "state"):
        op.create_index("ix_knowledge_facts_" + col, "knowledge_facts", [col])


def downgrade():
    op.drop_table("knowledge_facts")

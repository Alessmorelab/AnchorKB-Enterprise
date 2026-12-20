"""Library boundaries, atomic publication and request traces."""

from alembic import op

revision = "b2657cb8cd09"
down_revision = "ae5010803aca"
branch_labels = depends_on = None


def upgrade():
    for statement in [
        "CREATE TABLE libraries(id serial primary key,name varchar(100) unique not null, archived boolean not null default false)",
        "INSERT INTO libraries(name) VALUES ('默认知识库')",
        "CREATE TABLE library_members(library_id int references libraries on delete cascade,user_id uuid references users on delete cascade,role varchar(16) not null,primary key(library_id,user_id))",
        *[
            f"ALTER TABLE {name} ADD COLUMN library_id int NOT NULL DEFAULT 1 REFERENCES libraries"
            for name in ("documents", "conversations", "evaluation_runs")
        ],
        "DROP INDEX ix_documents_file_hash",
        "CREATE UNIQUE INDEX ix_library_hash ON documents(library_id,file_hash)",
        "ALTER TABLE documents ADD COLUMN pending jsonb, ADD COLUMN versions jsonb NOT NULL DEFAULT '[]'",
        "CREATE INDEX ix_library_chat ON conversations(library_id,user_id)",
        "CREATE TABLE query_traces(id uuid primary key,library_id int references libraries,user_id uuid,created_at timestamptz not null default now(),payload jsonb not null)",
        "CREATE INDEX ix_trace_time ON query_traces(library_id,created_at DESC)",
        "CREATE TABLE entity_aliases(library_id int references libraries,alias varchar(100),canonical varchar(100) not null,primary key(library_id,alias))",
        "CREATE TABLE experiments(id uuid primary key,library_id int references libraries,created_at timestamptz not null default now(),details jsonb not null)",
    ]:
        op.execute(statement)


def downgrade():
    op.execute(
        """DO $$ BEGIN IF EXISTS(SELECT 1 FROM libraries WHERE id<>1) OR EXISTS(SELECT 1 FROM documents WHERE pending IS NOT NULL OR versions<>'[]') THEN RAISE EXCEPTION 'Archive library and version data before downgrade'; END IF; END $$"""
    )
    for table in ("experiments", "entity_aliases", "query_traces", "library_members"):
        op.drop_table(table)
    op.execute("ALTER TABLE documents DROP COLUMN pending,DROP COLUMN versions")
    op.execute("DROP INDEX ix_library_hash")
    op.execute("CREATE UNIQUE INDEX ix_documents_file_hash ON documents(file_hash)")
    for table in ("documents", "conversations", "evaluation_runs"):
        op.drop_column(table, "library_id")
    op.drop_table("libraries")

"""撤销误报的词条冲突，恢复被隔离的原文。

旧规则把同一份文件列出的多个值（如各密级的保密期限），以及“文档编号”“生效日期”之类的
文件头字段判为新旧冲突。待审核的事实会隔离整段原文，用户因此查不到这些内容，
管理员无论采用还是驳回都无法恢复。与其他文件的真实冲突仍保留待审核。
"""

from alembic import op

revision = "a7d4c1f08b35"
down_revision = "e9a4c3d27b60"
branch_labels = None
depends_on = None

_NOT_SUBJECT = (
    r"^((文档|文件|制度|课件)?(编号|文号|版本号?|密级)|(生效|发布|施行|实施|修订|签发)日期|"
    r"归口部门|责任部门|编制部门|编制|签发人|负责人|联系人|(证券|股票)代码|"
    r"适用(范围|对象|产品)|第?\s*\d+\s*列|列\s*\d+)$"
)


def upgrade() -> None:
    op.execute(
        f"DELETE FROM knowledge_facts WHERE btrim(subject) ~ '{_NOT_SUBJECT}'"
    )
    op.execute(
        """
        UPDATE knowledge_facts AS f
        SET state = 'active',
            revision = f.revision + 1,
            history = f.history || jsonb_build_array(jsonb_build_object(
                'state', 'active', 'actor', '系统升级', 'at', now()))
        FROM document_chunks c JOIN documents d ON d.id = c.document_id
        WHERE f.chunk_id = c.id AND f.state = 'pending'
          AND NOT EXISTS (
            SELECT 1
            FROM knowledge_facts o
            JOIN document_chunks oc ON oc.id = o.chunk_id
            JOIN documents od ON od.id = oc.document_id
            WHERE o.subject = f.subject AND o.relation = f.relation
              AND o.target <> f.target AND o.state = 'active'
              AND od.id <> d.id AND od.library_id = d.library_id
              AND od.status = 'ready'
              AND od.permission_tags @> d.permission_tags
              AND od.permission_tags <@ d.permission_tags
          )
        """
    )


def downgrade() -> None:
    """只修正数据，没有结构变化。被删除的文件头字段会在文档重新索引时按旧规则生成。"""

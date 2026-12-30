"""Persistent P4 execution approval consumption."""

from alembic import op

revision = "0008_p4_execution_approvals"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE p4_execution_approvals (
            id UUID PRIMARY KEY,
            actor_id UUID NOT NULL,
            task_id UUID NOT NULL,
            tool_name TEXT NOT NULL,
            argument_hash VARCHAR(64) NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
            requested_at TIMESTAMPTZ NOT NULL
                DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMPTZ NOT NULL,
            decided_at TIMESTAMPTZ,
            decided_by UUID,
            consumed_at TIMESTAMPTZ,
            CHECK (
                status IN (
                    'PENDING',
                    'APPROVED',
                    'REJECTED',
                    'EXPIRED'
                )
            ),
            CHECK (expires_at > requested_at),
            CHECK (
                consumed_at IS NULL OR status = 'APPROVED'
            )
        )
    """)


def downgrade():
    op.execute("DROP TABLE p4_execution_approvals")

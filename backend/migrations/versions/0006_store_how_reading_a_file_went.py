"""store how reading a file went"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("status", sa.Text(), server_default="UNREAD", nullable=False),
        schema="app",
    )
    op.add_column(
        "documents",
        sa.Column("error", postgresql.JSONB(none_as_null=True), nullable=True),
        schema="app",
    )
    op.create_check_constraint(
        "ck_documents_status",
        "documents",
        "status IN ('UNREAD', 'READY', 'FAILED')",
        schema="app",
    )
    op.execute("""
        UPDATE app.documents SET status = 'READY'
        WHERE id IN (SELECT document_id FROM app.chunks)
    """)
    # The list of files is sorted, so the new index replaces the old one.
    op.create_index(
        "ix_documents_owner_id_created_at_id",
        "documents",
        ["owner_id", "created_at", "id"],
        schema="app",
    )
    op.drop_index("ix_documents_owner_id", table_name="documents", schema="app")


def downgrade() -> None:
    op.create_index("ix_documents_owner_id", "documents", ["owner_id"], schema="app")
    op.drop_index("ix_documents_owner_id_created_at_id", table_name="documents", schema="app")
    op.drop_constraint("ck_documents_status", "documents", schema="app")
    op.drop_column("documents", "error", schema="app")
    op.drop_column("documents", "status", schema="app")

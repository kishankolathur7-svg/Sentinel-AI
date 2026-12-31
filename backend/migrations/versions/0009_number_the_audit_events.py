"""number the audit events for the hash chain"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008_p4_execution_approvals"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Older events keep null: they were saved without a hash, and nobody may change them.
    op.add_column(
        "audit_events", sa.Column("sequence", sa.BigInteger(), nullable=True), schema="app"
    )
    op.create_index(
        "uq_audit_events_sequence", "audit_events", ["sequence"], unique=True, schema="app"
    )


def downgrade() -> None:
    op.drop_index("uq_audit_events_sequence", table_name="audit_events", schema="app")
    op.drop_column("audit_events", "sequence", schema="app")

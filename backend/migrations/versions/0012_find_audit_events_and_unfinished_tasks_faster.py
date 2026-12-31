"""find audit events and unfinished tasks faster"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

_AUDIT_INDEXES = {
    "ix_audit_events_event_type_created_at_id": ["event_type", "created_at", "id"],
    "ix_audit_events_trace_id": ["trace_id"],
    "ix_audit_events_actor_id": ["actor_id"],
    "ix_audit_events_document_id": ["document_id"],
}


def upgrade() -> None:
    for name, columns in _AUDIT_INDEXES.items():
        op.create_index(name, "audit_events", columns, schema="app")
    op.create_index(
        "ix_tasks_unfinished",
        "tasks",
        ["updated_at"],
        schema="app",
        postgresql_where=sa.text("status IN ('QUEUED', 'RUNNING')"),
    )


def downgrade() -> None:
    op.drop_index("ix_tasks_unfinished", table_name="tasks", schema="app")
    for name in reversed(_AUDIT_INDEXES):
        op.drop_index(name, table_name="audit_events", schema="app")

"""create documents tasks and audit events"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("task_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column(
            "details", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False
        ),
        sa.Column("trace_id", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_hash", sa.Text(), nullable=True),
        sa.Column("event_hash", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        schema="app",
    )
    op.create_index(
        "ix_audit_events_created_at_id",
        "audit_events",
        ["created_at", "id"],
        unique=False,
        schema="app",
    )
    op.create_index(
        "ix_audit_events_task_id_created_at",
        "audit_events",
        ["task_id", "created_at"],
        unique=False,
        schema="app",
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        schema="app",
    )
    op.create_index("ix_documents_owner_id", "documents", ["owner_id"], unique=False, schema="app")
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("request", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("intent", sa.Text(), nullable=True),
        sa.Column(
            "result", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "error", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("is_mock", sa.Boolean(), nullable=False),
        sa.Column("trace_id", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["app.documents.id"], name="fk_tasks_document_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_id", "idempotency_key", name="uq_tasks_owner_id_idempotency_key"
        ),
        schema="app",
    )
    op.create_index("ix_tasks_document_id", "tasks", ["document_id"], unique=False, schema="app")
    op.create_index(
        "ix_tasks_owner_id_created_at_id",
        "tasks",
        ["owner_id", "created_at", "id"],
        unique=False,
        schema="app",
    )
    op.execute("""
        CREATE FUNCTION app.refuse_audit_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit events cannot be changed or deleted';
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER audit_events_add_only
        BEFORE UPDATE OR DELETE OR TRUNCATE ON app.audit_events
        FOR EACH STATEMENT EXECUTE FUNCTION app.refuse_audit_change()
    """)


def downgrade() -> None:
    op.drop_index("ix_tasks_owner_id_created_at_id", table_name="tasks", schema="app")
    op.drop_index("ix_tasks_document_id", table_name="tasks", schema="app")
    op.drop_table("tasks", schema="app")
    op.drop_index("ix_documents_owner_id", table_name="documents", schema="app")
    op.drop_table("documents", schema="app")
    op.drop_index("ix_audit_events_task_id_created_at", table_name="audit_events", schema="app")
    op.drop_index("ix_audit_events_created_at_id", table_name="audit_events", schema="app")
    op.drop_table("audit_events", schema="app")
    op.execute("DROP FUNCTION app.refuse_audit_change()")

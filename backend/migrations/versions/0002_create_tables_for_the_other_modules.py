"""create tables for the other modules"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_checkpoints",
        sa.Column("stream_id", sa.Uuid(), nullable=False),
        sa.Column("sequence", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("event_hash", sa.Text(), nullable=False),
        sa.Column("signed_digest", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("stream_id", "sequence"),
        schema="app",
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("role IN ('user', 'auditor', 'admin')", name="ck_users_role"),
        sa.PrimaryKeyConstraint("id"),
        schema="app",
    )
    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding_model", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"], ["app.documents.id"], name="fk_chunks_document_id"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "document_id", "ordinal", "embedding_model", name="uq_chunks_document_ordinal_model"
        ),
        schema="app",
    )
    op.create_table(
        "artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("sha256", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["app.tasks.id"], name="fk_artifacts_task_id"),
        sa.PrimaryKeyConstraint("id"),
        schema="app",
    )
    op.create_index("ix_artifacts_task_id", "artifacts", ["task_id"], unique=False, schema="app")
    op.create_table(
        "checkpoints",
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column(
            "state", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["app.tasks.id"], name="fk_checkpoints_task_id"),
        sa.PrimaryKeyConstraint("task_id"),
        schema="app",
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["app.tasks.id"], name="fk_jobs_task_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", name="uq_jobs_task_id"),
        schema="app",
    )
    op.create_index(
        "ix_jobs_state_available_at", "jobs", ["state", "available_at"], unique=False, schema="app"
    )
    op.create_table(
        "task_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column(
            "arguments", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=False
        ),
        sa.Column("input_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("artifact_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["artifact_id"], ["app.artifacts.id"], name="fk_task_steps_artifact_id"
        ),
        sa.ForeignKeyConstraint(["task_id"], ["app.tasks.id"], name="fk_task_steps_task_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "ordinal", name="uq_task_steps_task_id_ordinal"),
        schema="app",
    )
    op.create_index(
        "ix_task_steps_artifact_id", "task_steps", ["artifact_id"], unique=False, schema="app"
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.Text(), nullable=False),
        sa.Column(
            "tool_arguments",
            postgresql.JSONB(none_as_null=True, astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("input_hash", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')", name="ck_approvals_status"
        ),
        sa.ForeignKeyConstraint(["step_id"], ["app.task_steps.id"], name="fk_approvals_step_id"),
        sa.ForeignKeyConstraint(["task_id"], ["app.tasks.id"], name="fk_approvals_task_id"),
        sa.PrimaryKeyConstraint("id"),
        schema="app",
    )
    op.create_index("ix_approvals_step_id", "approvals", ["step_id"], unique=False, schema="app")
    op.create_index("ix_approvals_task_id", "approvals", ["task_id"], unique=False, schema="app")


def downgrade() -> None:
    op.drop_index("ix_approvals_task_id", table_name="approvals", schema="app")
    op.drop_index("ix_approvals_step_id", table_name="approvals", schema="app")
    op.drop_table("approvals", schema="app")
    op.drop_index("ix_task_steps_artifact_id", table_name="task_steps", schema="app")
    op.drop_table("task_steps", schema="app")
    op.drop_index("ix_jobs_state_available_at", table_name="jobs", schema="app")
    op.drop_table("jobs", schema="app")
    op.drop_table("checkpoints", schema="app")
    op.drop_index("ix_artifacts_task_id", table_name="artifacts", schema="app")
    op.drop_table("artifacts", schema="app")
    op.drop_table("chunks", schema="app")
    op.drop_table("users", schema="app")
    op.drop_table("audit_checkpoints", schema="app")

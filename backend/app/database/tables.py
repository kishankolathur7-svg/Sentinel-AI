"""The tables. After changing them, add a migration (see backend/migrations/README.md).

They live in their own schema, because Supabase can publish the `public` schema through its own
web API. Only our API may read these tables.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

# Not named after the database user, because PostgreSQL treats a schema with that name specially.
SCHEMA = "app"
metadata = MetaData(schema=SCHEMA)


def _json(name: str, *, nullable: bool) -> Column:
    # none_as_null: Python's None becomes an empty column, not the JSON value `null`.
    return Column(name, JSONB(none_as_null=True), nullable=nullable)


documents = Table(
    "documents",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", Uuid, nullable=False),
    Column("filename", Text, nullable=False),
    Column("content_type", Text, nullable=False),
    Column("size_bytes", BigInteger, nullable=False),
    Column("sha256", Text, nullable=False),
    # The default is for servers that still run older code.
    Column("status", Text, nullable=False, server_default="UNREAD"),
    _json("error", nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint("status IN ('UNREAD', 'READY', 'FAILED')", name="ck_documents_status"),
    Index("ix_documents_owner_id_created_at_id", "owner_id", "created_at", "id"),
)

tasks = Table(
    "tasks",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", Uuid, nullable=False),
    # Not part of the Task contract. It stops a retry from creating a second task.
    Column("idempotency_key", Text, nullable=False),
    Column(
        "document_id", Uuid, ForeignKey(documents.c.id, name="fk_tasks_document_id"), nullable=True
    ),
    Column("request", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("intent", Text, nullable=True),
    _json("result", nullable=True),
    _json("error", nullable=True),
    Column("is_mock", Boolean, nullable=False),
    Column("trace_id", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("owner_id", "idempotency_key", name="uq_tasks_owner_id_idempotency_key"),
    Index("ix_tasks_owner_id_created_at_id", "owner_id", "created_at", "id"),
    Index("ix_tasks_document_id", "document_id"),
    # Only the few tasks that wait or run, so it stays small.
    Index(
        "ix_tasks_unfinished",
        "updated_at",
        postgresql_where=text("status IN ('QUEUED', 'RUNNING')"),
    ),
)

# A trigger, made in the first migration, refuses every change to saved events.
# There are no foreign keys, so events can outlive the tasks and documents they describe.
audit_events = Table(
    "audit_events",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("actor_id", Uuid, nullable=True),
    Column("task_id", Uuid, nullable=True),
    Column("document_id", Uuid, nullable=True),
    Column("event_type", Text, nullable=False),
    _json("details", nullable=False),
    Column("trace_id", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("previous_hash", Text, nullable=True),
    Column("event_hash", Text, nullable=True),
    # The place in the hash chain (app/audit/hash_chain.py). Null for events from before the chain.
    Column("sequence", BigInteger, nullable=True),
    Index("uq_audit_events_sequence", "sequence", unique=True),
    Index("ix_audit_events_created_at_id", "created_at", "id"),
    Index("ix_audit_events_task_id_created_at", "task_id", "created_at"),
    Index("ix_audit_events_event_type_created_at_id", "event_type", "created_at", "id"),
    # The search looks in all of these. If one has no index, it must read every event.
    Index("ix_audit_events_trace_id", "trace_id"),
    Index("ix_audit_events_actor_id", "actor_id"),
    Index("ix_audit_events_document_id", "document_id"),
)

# --- Tables from section 14 of the handbook ---
# The API uses `users` and `chunks`. Nothing reads or writes the others today. The owner of each
# part may still change them.


def _task_id(table: str, **options) -> Column:
    key = ForeignKey(tasks.c.id, name=f"fk_{table}_task_id")
    return Column("task_id", Uuid, key, nullable=False, **options)


# P1: everyone who made an account. The database copies them from Supabase's `auth.users` at every
# login (migration 0003), so changes made here are overwritten. `id` is the `sub` claim of the login
# token. The tables `admins` and `auditors` decide the role.
users = Table(
    "users",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("email", Text, nullable=True),
    Column("name", Text, nullable=True),
    # For example {google,github,email}
    Column("login_methods", ARRAY(Text), nullable=False, server_default="{}"),
    Column("role", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_login_at", DateTime(timezone=True), nullable=True),
    CheckConstraint("role IN ('user', 'auditor', 'admin')", name="ck_users_role"),
)

# P1: the emails of people with more rights, from the admin dashboard or written by hand in
# Supabase. The database puts the role into their login (migration 0007). People can be added
# before they have an account.
admins, auditors = (
    Table(
        name,
        metadata,
        Column("email", Text, primary_key=True),
        Column("added_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        CheckConstraint("email LIKE '%_@_%'", name=f"ck_{name}_is_an_email"),
    )
    for name in ("admins", "auditors")
)

# P2 and P3: pieces of a document for search. The embedding is a plain list of numbers, because its
# length depends on the model. The search turns it into a pgvector `vector`.
chunks = Table(
    "chunks",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column(
        "document_id",
        Uuid,
        ForeignKey(documents.c.id, name="fk_chunks_document_id"),
        nullable=False,
    ),
    Column("ordinal", Integer, nullable=False),
    Column("page", Integer, nullable=True),
    Column("text", Text, nullable=False),
    Column("embedding_model", Text, nullable=False),
    Column("embedding", ARRAY(Float), nullable=False),
    UniqueConstraint(
        "document_id", "ordinal", "embedding_model", name="uq_chunks_document_ordinal_model"
    ),
)

# P5: files that a task produced. The file itself is in storage, under `storage_key`.
artifacts = Table(
    "artifacts",
    metadata,
    Column("id", Uuid, primary_key=True),
    _task_id("artifacts"),
    Column("storage_key", Text, nullable=False),
    Column("content_type", Text, nullable=False),
    Column("sha256", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Index("ix_artifacts_task_id", "task_id"),
)

# P5: one row for each tool call. Redact `arguments` before saving them.
task_steps = Table(
    "task_steps",
    metadata,
    Column("id", Uuid, primary_key=True),
    _task_id("task_steps"),
    Column("ordinal", Integer, nullable=False),
    Column("tool", Text, nullable=False),
    _json("arguments", nullable=False),
    Column("input_hash", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("attempt", Integer, nullable=False),
    Column(
        "artifact_id",
        Uuid,
        ForeignKey(artifacts.c.id, name="fk_task_steps_artifact_id"),
        nullable=True,
    ),
    UniqueConstraint("task_id", "ordinal", name="uq_task_steps_task_id_ordinal"),
    Index("ix_task_steps_artifact_id", "artifact_id"),
)

# P5: the worker's queue. A worker owns a job until `lease_until`.
jobs = Table(
    "jobs",
    metadata,
    Column("id", Uuid, primary_key=True),
    _task_id("jobs"),
    Column("state", Text, nullable=False),
    Column("lease_until", DateTime(timezone=True), nullable=True),
    Column("heartbeat_at", DateTime(timezone=True), nullable=True),
    Column("attempts", Integer, nullable=False),
    Column("available_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("task_id", name="uq_jobs_task_id"),
    Index("ix_jobs_state_available_at", "state", "available_at"),
)

# P5: where the agent continues after a crash.
checkpoints = Table(
    "checkpoints",
    metadata,
    _task_id("checkpoints", primary_key=True),
    _json("state", nullable=False),
    Column("version", Integer, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

# P4: matches the Approval contract. `input_hash` ties a decision to one exact tool call.
approvals = Table(
    "approvals",
    metadata,
    Column("id", Uuid, primary_key=True),
    _task_id("approvals"),
    Column(
        "step_id", Uuid, ForeignKey(task_steps.c.id, name="fk_approvals_step_id"), nullable=False
    ),
    Column("tool_name", Text, nullable=False),
    _json("tool_arguments", nullable=False),
    Column("input_hash", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("requested_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    Column("decided_at", DateTime(timezone=True), nullable=True),
    Column("decided_by", Uuid, nullable=True),
    CheckConstraint(
        "status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')", name="ck_approvals_status"
    ),
    Index("ix_approvals_task_id", "task_id"),
    Index("ix_approvals_step_id", "step_id"),
)

# P4: an approval that can be used once (app/safety/postgres_approval_security.py). Nothing adds
# rows yet. Migration 0008 made this table, so its rules have the names that PostgreSQL chose.
p4_execution_approvals = Table(
    "p4_execution_approvals",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("actor_id", Uuid, nullable=False),
    Column("task_id", Uuid, nullable=False),
    Column("tool_name", Text, nullable=False),
    Column("argument_hash", String(64), nullable=False),
    Column("status", String(16), nullable=False, server_default="PENDING"),
    Column(
        "requested_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    ),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=True),
    Column("decided_by", Uuid, nullable=True),
    Column("consumed_at", DateTime(timezone=True), nullable=True),
    CheckConstraint(
        "status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED')",
        name="p4_execution_approvals_status_check",
    ),
    CheckConstraint("expires_at > requested_at", name="p4_execution_approvals_check"),
    CheckConstraint(
        "consumed_at IS NULL OR status = 'APPROVED'", name="p4_execution_approvals_check1"
    ),
)

# P3: signed proof of how far a chain of audit events reached. Used with the hash chain.
audit_checkpoints = Table(
    "audit_checkpoints",
    metadata,
    Column("stream_id", Uuid, primary_key=True),
    Column("sequence", BigInteger, primary_key=True, autoincrement=False),
    Column("event_hash", Text, nullable=False),
    Column("signed_digest", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

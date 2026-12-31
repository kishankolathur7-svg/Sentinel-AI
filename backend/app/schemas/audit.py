from typing import Any, Literal
from uuid import UUID, uuid4

from app.schemas.audit_clock import next_audit_timestamp
from app.schemas.common import Contract, UtcDatetime
from app.schemas.task import TaskStatus


class AuditEvent(Contract):
    id: UUID
    # Null when a person did not cause the event, for example the worker did.
    actor_id: UUID | None
    task_id: UUID | None
    document_id: UUID | None
    # A short name such as "task.created".
    event_type: str
    # Never put secrets, tokens or file contents in here.
    details: dict[str, Any]
    trace_id: str
    created_at: UtcDatetime
    # Both stay null until P3 builds the hash chain.
    previous_hash: str | None
    event_hash: str | None


class BlockedRequests(Contract):
    # The rules of the safety check that these requests broke.
    rules: list[str]
    count: int


class AuditOverview(Contract):
    """What happened to everyone's requests since `from`."""

    blocked_requests: list[BlockedRequests]
    # Requests that passed the first check, by how far they are now. Others are left out.
    tasks: dict[TaskStatus, int]
    # Failed tasks by error code. OUTPUT_BLOCKED means that a safety check stopped the answer.
    failures: dict[str, int]


ProblemKind = Literal["request", "answer", "task"]


class Problem(Contract):
    """A request or answer that a safety check stopped, or a task that failed."""

    id: UUID
    kind: ProblemKind
    created_at: UtcDatetime
    # Null if this person has no name or no account any more.
    person: str | None
    # Which rules of the safety check matched. Empty for a failed task.
    rules: list[str]
    # Why a task failed. Null for the others.
    code: str | None
    task_id: UUID | None
    trace_id: str


class AuditEventPage(Contract):
    items: list[AuditEvent]
    # Send this back as `cursor` to get the next page. Null means there are no more.
    next_cursor: str | None


def new_audit_event(
    event_type: str,
    *,
    actor_id: UUID | None,
    trace_id: str,
    details: dict[str, Any],
    task_id: UUID | None = None,
    document_id: UUID | None = None,
) -> AuditEvent:
    return AuditEvent(
        id=uuid4(),
        actor_id=actor_id,
        task_id=task_id,
        document_id=document_id,
        event_type=event_type,
        details=details,
        trace_id=trace_id,
        created_at=next_audit_timestamp(),
        previous_hash=None,
        event_hash=None,
    )

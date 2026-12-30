from typing import Any
from uuid import UUID, uuid4

from app.schemas.common import Contract, UtcDatetime, utc_now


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
        created_at=utc_now(),
        previous_hash=None,
        event_hash=None,
    )

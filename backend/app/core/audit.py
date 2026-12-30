from typing import Any
from uuid import UUID, uuid4

from app.schemas.audit import AuditEvent
from app.schemas.common import utc_now


def new_audit_event(
    event_type: str,
    *,
    actor_id: UUID | None,
    trace_id: str,
    details: dict[str, Any],
    task_id: UUID | None = None,
    document_id: UUID | None = None,
) -> AuditEvent:
    """`actor_id` is None when the server did it by itself, not a person."""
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

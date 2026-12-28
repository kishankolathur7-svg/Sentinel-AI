from typing import Any
from uuid import UUID

from app.schemas.common import Contract, UtcDatetime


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

from typing import Any
from uuid import UUID, uuid4

from app.auth.models import Role
from app.schemas.audit import AuditEvent, Problem, ProblemKind
from app.schemas.audit_clock import next_audit_timestamp

# The audit event of each kind of problem.
PROBLEM_EVENTS: dict[ProblemKind, str] = {
    "request": "safety.input_blocked",
    "answer": "safety.output_blocked",
    "task": "task.failed",
}
# A stopped answer also makes its task fail with this code. That is one problem, not two.
STOPPED_ANSWER = "OUTPUT_BLOCKED"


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
        created_at=next_audit_timestamp(),
        previous_hash=None,
        event_hash=None,
    )


def new_role_event(
    old: Role, new: Role, *, user_id: UUID | None, actor_id: UUID, trace_id: str
) -> AuditEvent:
    """Without the email, because nobody can ever delete an event."""
    return new_audit_event(
        "role.changed",
        actor_id=actor_id,
        trace_id=trace_id,
        details={
            "old_role": old.value,
            "new_role": new.value,
            "user_id": str(user_id) if user_id else None,
        },
    )


def to_problem(event: AuditEvent, person: str | None) -> Problem:
    kinds = {event_type: kind for kind, event_type in PROBLEM_EVENTS.items()}
    return Problem(
        id=event.id,
        kind=kinds[event.event_type],
        created_at=event.created_at,
        person=person,
        rules=event.details.get("violations", []),
        code=event.details.get("code"),
        task_id=event.task_id,
        trace_id=event.trace_id,
    )

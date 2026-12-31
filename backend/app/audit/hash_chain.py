"""Makes secret changes to the audit log visible.

Every event gets a number and a hash: a fingerprint of its own data AND of the hash of the event
before it. Changing, removing or moving one event breaks every link after it.
"""

import hashlib
import json
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Any, NamedTuple

from app.schemas.audit import AuditCheck, AuditEvent, ChainProblem


class ChainEnd(NamedTuple):
    """The last event of the chain. The next one is linked to it."""

    sequence: int
    event_hash: str


START = ChainEnd(sequence=0, event_hash="0" * 64)


def link_events(events: Sequence[AuditEvent], end: ChainEnd) -> list[AuditEvent]:
    """Give each event its number and hashes. Nobody else may add events in the meantime."""
    linked = []
    for event in events:
        changes = {"sequence": end.sequence + 1, "previous_hash": end.event_hash}
        event = event.model_copy(update=changes)
        event = event.model_copy(update={"event_hash": calculate_hash(event)})
        linked.append(event)
        end = ChainEnd(event.sequence, event.event_hash)
    return linked


def calculate_hash(event: AuditEvent) -> str:
    """The fingerprint of everything in this event, except the fingerprint itself."""
    data = {
        "id": str(event.id),
        "sequence": event.sequence,
        "actor_id": str(event.actor_id) if event.actor_id else None,
        "task_id": str(event.task_id) if event.task_id else None,
        "document_id": str(event.document_id) if event.document_id else None,
        "event_type": event.event_type,
        "details": _same_numbers(json.loads(json.dumps(event.details))),
        "trace_id": event.trace_id,
        "created_at": event.created_at.isoformat(timespec="microseconds"),
        "previous_hash": event.previous_hash,
    }
    text = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def check_chain(
    events: Iterable[AuditEvent], *, unprotected: int, known_hash: str | None = None
) -> AuditCheck:
    """Check events in the order of their number. Stops at the first problem.

    `known_hash` is a `last_hash` that someone wrote down earlier. It must still be in the chain.
    Without it, nobody can see that the newest events were removed or the whole chain was replaced.
    """
    end = START
    checked = 0
    found_known_hash = known_hash is None
    problem = None
    for event in events:
        problem = _find_problem(event, end)
        if problem:
            break
        checked += 1
        end = ChainEnd(event.sequence, event.event_hash)
        found_known_hash = found_known_hash or event.event_hash == known_hash

    if problem is None and not found_known_hash:
        problem = ChainProblem(kind="known_hash_missing", sequence=None, event_id=None)
    return AuditCheck(
        ok=problem is None,
        checked=checked,
        unprotected=unprotected,
        last_sequence=end.sequence,
        last_hash=end.event_hash if checked else None,
        problem=problem,
    )


def _find_problem(event: AuditEvent, end: ChainEnd) -> ChainProblem | None:
    if event.sequence != end.sequence + 1:
        return ChainProblem(kind="event_missing", sequence=end.sequence + 1, event_id=None)
    if event.event_hash != calculate_hash(event):
        return ChainProblem(kind="event_changed", sequence=event.sequence, event_id=event.id)
    if event.previous_hash != end.event_hash:
        return ChainProblem(kind="link_broken", sequence=event.sequence, event_id=event.id)
    return None


def _same_numbers(value: Any) -> Any:
    """PostgreSQL gives 1e23 back as a whole number, and -0.0 as 0. Write both the same way."""
    if isinstance(value, dict):
        return {key: _same_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_same_numbers(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(Decimal(repr(value)))
    return value

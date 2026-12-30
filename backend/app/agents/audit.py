"""Structured audit logging helper for the Sentinel-AI agent system.

Builds ``app.schemas.audit.AuditEvent`` instances with consistent ``task_id``,
``document_id`` and ``trace_id`` while redacting sensitive keys so secrets,
tokens and raw file contents are never persisted to audit logs.
"""

from typing import Any
from uuid import UUID, uuid4

from app.core.repositories import AuditRepository
from app.schemas.audit import AuditEvent
from app.schemas.common import utc_now

_REDACTED_KEYS = frozenset(
    {
        "authorization",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "password",
        "api_key",
        "apikey",
        "content",
        "raw_content",
        "document_bytes",
    }
)


def redact_details(details: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys before writing to audit records."""
    sanitized: dict[str, Any] = {}
    for key, value in details.items():
        if key.lower() in _REDACTED_KEYS:
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, dict):
            sanitized[key] = redact_details(value)
        elif isinstance(value, list):
            sanitized[key] = [
                redact_details(item) if isinstance(item, dict) else item for item in value
            ]
        elif isinstance(value, bytes):
            sanitized[key] = f"[BYTES:{len(value)}]"
        else:
            sanitized[key] = value
    return sanitized


class AgentAuditLogger:
    """Emit structured AuditEvents to an optional AuditRepository and in-memory log."""

    def __init__(self, repository: AuditRepository | None = None) -> None:
        self._repository = repository
        self.events: list[AuditEvent] = []

    def record(
        self,
        event_type: str,
        *,
        task_id: UUID,
        trace_id: str,
        document_id: UUID | None = None,
        actor_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        """Create, store, and optionally persist a redacted AuditEvent."""
        event = AuditEvent(
            id=uuid4(),
            actor_id=actor_id,
            task_id=task_id,
            document_id=document_id,
            event_type=event_type,
            details=redact_details(details or {}),
            trace_id=trace_id,
            created_at=utc_now(),
            previous_hash=None,
            event_hash=None,
        )
        self.events.append(event)
        if self._repository is not None:
            self._repository.add(event)
        return event

    def as_dicts(self) -> list[dict[str, Any]]:
        """Return recorded events as JSON-serializable dictionaries."""
        return [event.model_dump(mode="json") for event in self.events]

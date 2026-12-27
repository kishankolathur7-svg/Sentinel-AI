"""Hands each route the storage it needs, chosen once in `create_app()`."""

from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import Depends, Request

from app.core.repositories import (
    AuditRepository,
    DocumentRepository,
    FileStorage,
    TaskRepository,
)
from app.schemas.audit import AuditEvent
from app.schemas.common import utc_now


@dataclass(frozen=True)
class Repositories:
    documents: DocumentRepository
    tasks: TaskRepository
    audit: AuditRepository
    files: FileStorage


def get_repositories(request: Request) -> Repositories:
    return request.app.state.repositories


def get_trace_id(request: Request) -> str:
    return request.state.trace_id


Repos = Annotated[Repositories, Depends(get_repositories)]
TraceId = Annotated[str, Depends(get_trace_id)]


def new_audit_event(
    event_type: str,
    *,
    actor_id: UUID,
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

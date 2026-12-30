"""Hands each route the storage and services it needs, chosen once in `create_app()`."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from app.core.repositories import (
    AuditRepository,
    DocumentRepository,
    FileStorage,
    TaskRepository,
)
from app.schemas.audit import new_audit_event as new_audit_event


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

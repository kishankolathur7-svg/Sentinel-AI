from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import Repos
from app.api.pagination import decode_cursor, encode_cursor
from app.auth.dependencies import require_role
from app.auth.models import Role
from app.core.repositories import ListPosition
from app.schemas.audit import AuditEventPage
from app.schemas.common import UtcDatetime

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/events", dependencies=[Depends(require_role(Role.AUDITOR, Role.ADMIN))])
def list_audit_events(
    repos: Repos,
    event_type: Annotated[
        str | None, Query(alias="type", pattern=r"^[\w.]+$", max_length=100)
    ] = None,
    task_id: UUID | None = None,
    created_from: Annotated[UtcDatetime | None, Query(alias="from")] = None,
    created_to: Annotated[UtcDatetime | None, Query(alias="to")] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AuditEventPage:
    """Everyone's events, newest first. Only for auditors and admins."""
    # Ask for one extra event to find out whether another page exists.
    events = repos.audit.list(
        event_type=event_type,
        task_id=task_id,
        created_from=created_from,
        created_to=created_to,
        after=decode_cursor(cursor) if cursor else None,
        limit=limit + 1,
    )
    items = events[:limit]
    next_cursor = None
    if len(events) > limit:
        next_cursor = encode_cursor(ListPosition(items[-1].created_at, items[-1].id))
    return AuditEventPage(items=items, next_cursor=next_cursor)

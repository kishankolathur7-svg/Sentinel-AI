from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import Repos
from app.api.pagination import decode_cursor, encode_cursor
from app.auth.dependencies import require_role
from app.auth.models import Role
from app.core.repositories import ListPosition
from app.schemas.audit import AuditEventPage, AuditOverview, Problem, ProblemKind
from app.schemas.common import UtcDatetime

router = APIRouter(
    prefix="/audit",
    tags=["audit"],
    dependencies=[Depends(require_role(Role.AUDITOR, Role.ADMIN))],
)

Since = Annotated[UtcDatetime, Query(alias="from")]


@router.get("/overview")
def get_audit_overview(repos: Repos, since: Since) -> AuditOverview:
    """How many requests were stopped or failed, and why. Only for auditors and admins."""
    return AuditOverview(
        blocked_requests=repos.audit.count_blocked_requests(since),
        tasks=repos.tasks.count_by_status(since),
        failures=repos.tasks.count_failures(since),
    )


@router.get("/problems")
def list_problems(
    repos: Repos,
    since: Since,
    kind: ProblemKind | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[Problem]:
    """What was stopped or failed, newest first. Only for auditors and admins."""
    return repos.audit.list_problems(kind=kind, since=since, limit=limit)


@router.get("/events")
def list_audit_events(
    repos: Repos,
    event_type: Annotated[
        str | None, Query(alias="type", pattern=r"^[\w.]+$", max_length=100)
    ] = None,
    task_id: UUID | None = None,
    search: Annotated[
        str | None,
        Query(
            pattern=r"^[0-9A-Za-z-]+$",
            max_length=100,
            description="A complete id of a person, task or file, or a trace id",
        ),
    ] = None,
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
        search=search,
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

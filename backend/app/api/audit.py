import csv
import io
import json
from collections.abc import Iterator
from itertools import chain
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.api.dependencies import Repos
from app.api.pagination import decode_cursor, encode_cursor
from app.audit.hash_chain import check_chain
from app.auth.dependencies import require_role
from app.auth.models import Role
from app.core.repositories import ListPosition
from app.schemas.audit import (
    AuditCheck,
    AuditEvent,
    AuditEventPage,
    AuditOverview,
    Problem,
    ProblemKind,
)
from app.schemas.common import UtcDatetime

router = APIRouter(
    prefix="/audit",
    tags=["audit"],
    dependencies=[Depends(require_role(Role.AUDITOR, Role.ADMIN))],
)

Since = Annotated[UtcDatetime, Query(alias="from")]

EXPORT_COLUMNS = list(AuditEvent.model_fields)
EXPORT_BATCH = 500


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


@router.get("/verify")
def verify_audit_log(
    repos: Repos,
    known_hash: Annotated[
        str | None,
        Query(
            pattern=r"^[0-9a-f]{64}$",
            description="A `last_hash` from an earlier check. It must still be in the log",
        ),
    ] = None,
) -> AuditCheck:
    """Was any event changed, removed or moved? Only for auditors and admins."""
    return check_chain(
        repos.audit.read_chain(),
        unprotected=repos.audit.count_unprotected(),
        known_hash=known_hash,
    )


@router.get(
    "/export",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_audit_events(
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
) -> StreamingResponse:
    """The same events and options as `/audit/events`, as one CSV file."""

    def read_events() -> Iterator[AuditEvent]:
        after = None
        while True:
            events = repos.audit.list(
                event_type=event_type,
                task_id=task_id,
                search=search,
                created_from=created_from,
                created_to=created_to,
                after=after,
                limit=EXPORT_BATCH,
            )
            yield from events
            if len(events) < EXPORT_BATCH:
                return
            after = ListPosition(events[-1].created_at, events[-1].id)

    # Read the first event now, so a database problem still gives a normal error answer.
    events = read_events()
    first = next(events, None)
    rows = chain([] if first is None else [first], events)
    return StreamingResponse(
        _csv_lines(rows),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="audit-events.csv"'},
    )


def _csv_lines(events: Iterator[AuditEvent]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_COLUMNS)
    for event in events:
        values = event.model_dump(mode="json")
        values["details"] = json.dumps(values["details"], ensure_ascii=False)
        writer.writerow([_safe_cell(values[column]) for column in EXPORT_COLUMNS])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    yield buffer.getvalue()


def _safe_cell(value: str | int | None) -> str:
    """Excel runs a cell that starts with one of these signs as a formula, so add a quote."""
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value

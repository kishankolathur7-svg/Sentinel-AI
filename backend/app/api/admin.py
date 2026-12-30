from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import CurrentAI, Repos, TraceId
from app.api.pagination import decode_cursor, encode_cursor
from app.auth.dependencies import User, require_role
from app.auth.models import Role
from app.core.errors import ApiError
from app.core.repositories import NoLongerAdminError, OwnRoleError
from app.schemas.admin import AdminOverview, PersonPage, RoleChange, SystemInfo
from app.schemas.common import UtcDatetime

router = APIRouter(
    prefix="/admin", tags=["admin"], dependencies=[Depends(require_role(Role.ADMIN))]
)

Since = Annotated[UtcDatetime, Query(alias="from")]


@router.get("/overview")
def get_overview(request: Request, repos: Repos, ai: CurrentAI, since: Since) -> AdminOverview:
    """Numbers about everyone, and how the system is set up. Only for admins."""
    settings = request.app.state.settings
    return AdminOverview(
        people=repos.people.count(),
        logged_in_today=repos.people.count_logins(since + timedelta(days=6)),
        latest_logins=repos.people.latest_logins(4),
        tasks_per_day=repos.tasks.count_per_day(since, days=7),
        documents=repos.documents.count_by_status(),
        waiting=repos.people.waiting(),
        system=SystemInfo(
            storage="postgres" if request.app.state.engine else "memory",
            ai_model=None if ai.is_mock else settings.llm_model,
            dev_login_enabled=settings.dev_auth_enabled,
        ),
    )


@router.get("/people")
def list_people(
    user: User,
    repos: Repos,
    since: Since,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PersonPage:
    """Everyone with an account, newest first. Only for admins."""
    people, position = repos.people.list(
        reader_id=user.id,
        tasks_since=since,
        after=decode_cursor(cursor) if cursor else None,
        limit=limit,
    )
    return PersonPage(items=people, next_cursor=encode_cursor(position) if position else None)


@router.post("/roles", status_code=204)
def set_role(
    body: RoleChange, request: Request, user: User, repos: Repos, trace_id: TraceId
) -> None:
    """Give the person with this email a role. It counts from their next login."""
    try:
        repos.people.set_role(
            body.email,
            body.role,
            actor_id=user.id,
            trace_id=trace_id,
            # Test logins have no account.
            needs_account=not request.app.state.settings.dev_auth_enabled,
        )
    except OwnRoleError as exc:
        raise ApiError(
            409, "OWN_ROLE", "You cannot change your own role. Ask another admin."
        ) from exc
    except NoLongerAdminError as exc:
        raise ApiError(
            403, "FORBIDDEN", "You are not an admin any more. Log out and in again."
        ) from exc

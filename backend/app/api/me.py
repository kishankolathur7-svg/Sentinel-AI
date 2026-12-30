from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import Repos
from app.auth.dependencies import User
from app.schemas.common import UtcDatetime
from app.schemas.me import MyCounts, MyWeek

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/counts")
def get_my_counts(user: User, repos: Repos) -> MyCounts:
    """How many of your own tasks and files have each status."""
    return MyCounts(
        tasks=repos.tasks.count_own_by_status(user.id),
        documents=repos.documents.count_own_by_status(user.id),
    )


@router.get("/week")
def get_my_week(
    user: User, repos: Repos, since: Annotated[UtcDatetime, Query(alias="from")]
) -> MyWeek:
    """How many tasks you made on each of 7 days."""
    return MyWeek(tasks_per_day=repos.tasks.count_per_day(since, days=7, owner_id=user.id))

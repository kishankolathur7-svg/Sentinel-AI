from fastapi import APIRouter

from app.api.dependencies import Repos
from app.auth.dependencies import User
from app.schemas.me import MyCounts

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/counts")
def get_my_counts(user: User, repos: Repos) -> MyCounts:
    """How many of your own tasks and files have each status."""
    return MyCounts(
        tasks=repos.tasks.count_own_by_status(user.id),
        documents=repos.documents.count_own_by_status(user.id),
    )

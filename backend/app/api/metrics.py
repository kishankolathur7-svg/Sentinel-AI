from fastapi import APIRouter

from app.api.dependencies import Repos
from app.auth.dependencies import User
from app.schemas.common import utc_now
from app.schemas.metrics import Metrics

router = APIRouter(tags=["metrics"])


@router.get("/metrics")
def get_metrics(user: User, repos: Repos) -> Metrics:
    """Numbers about your own tasks."""
    summary = repos.tasks.summarize(user.id)
    return Metrics(
        total_tasks=sum(summary.tasks_by_status.values()),
        tasks_by_status=summary.tasks_by_status,
        average_duration_seconds=summary.average_duration_seconds,
        is_mock=summary.has_mock_tasks,
        generated_at=utc_now(),
    )

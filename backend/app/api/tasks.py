from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query

from app.api.dependencies import CurrentAI, Repos, Runner, TraceId
from app.api.pagination import decode_cursor, encode_cursor
from app.auth.dependencies import User
from app.core.audit import new_audit_event
from app.core.errors import ApiError, not_found
from app.core.repositories import IdempotencyConflictError, ListPosition
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskCreate, TaskPage, TaskStatus

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", status_code=202)
def create_task(
    body: TaskCreate,
    user: User,
    repos: Repos,
    ai: CurrentAI,
    runner: Runner,
    trace_id: TraceId,
    idempotency_key: Annotated[
        str,
        Header(
            min_length=1,
            max_length=255,
            description="A unique value for each new task. Send the same one again when retrying.",
        ),
    ],
) -> Task:
    """Start a task. It answers at once; ask for the task again to see how far it is."""
    if body.document_id and repos.documents.get(body.document_id, owner_id=user.id) is None:
        raise not_found("Document")

    now = utc_now()
    task = Task(
        id=uuid4(),
        owner_id=user.id,
        document_id=body.document_id,
        request=body.request,
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=ai.is_mock,
        trace_id=trace_id,
        created_at=now,
        updated_at=now,
        completed_at=None,
    )
    try:
        task, was_created = repos.tasks.create(task, idempotency_key)
    except IdempotencyConflictError as exc:
        raise ApiError(
            409,
            "IDEMPOTENCY_CONFLICT",
            "This Idempotency-Key was already used for a different task",
        ) from exc

    if was_created:
        repos.audit.add(
            new_audit_event(
                "task.created",
                actor_id=user.id,
                trace_id=trace_id,
                task_id=task.id,
                document_id=task.document_id,
                details={"status": task.status.value},
            )
        )
        runner.start(task)
    return task


@router.get("")
def list_tasks(
    user: User,
    repos: Repos,
    status: TaskStatus | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> TaskPage:
    """Your own tasks, newest first."""
    after = decode_cursor(cursor) if cursor else None
    # Ask for one extra task to find out whether another page exists.
    tasks = repos.tasks.list(user.id, status=status, after=after, limit=limit + 1)
    items = tasks[:limit]
    next_cursor = None
    if len(tasks) > limit:
        next_cursor = encode_cursor(ListPosition(items[-1].created_at, items[-1].id))
    return TaskPage(items=items, next_cursor=next_cursor)


@router.get("/{task_id}")
def get_task(task_id: UUID, user: User, repos: Repos) -> Task:
    task = repos.tasks.get(task_id, owner_id=user.id)
    if task is None:
        raise not_found("Task")
    return task

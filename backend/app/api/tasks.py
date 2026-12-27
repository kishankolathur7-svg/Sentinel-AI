import base64
import binascii
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query

from app.api.dependencies import Repos, TraceId, new_audit_event
from app.auth.dependencies import User
from app.core.errors import ApiError, not_found
from app.core.repositories import IdempotencyConflictError, TaskPosition
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskCreate, TaskPage, TaskStatus

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.post("", status_code=202)
def create_task(
    body: TaskCreate,
    user: User,
    repos: Repos,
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
    """Queue a task. There is no worker yet, so it stays QUEUED and is marked as a mock."""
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
        is_mock=True,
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
    after = _decode_cursor(cursor) if cursor else None
    # Ask for one extra task to find out whether another page exists.
    tasks = repos.tasks.list(user.id, status=status, after=after, limit=limit + 1)
    items = tasks[:limit]
    has_more = len(tasks) > limit
    return TaskPage(items=items, next_cursor=_encode_cursor(items[-1]) if has_more else None)


@router.get("/{task_id}")
def get_task(task_id: UUID, user: User, repos: Repos) -> Task:
    task = repos.tasks.get(task_id, owner_id=user.id)
    if task is None:
        raise not_found("Task")
    return task


def _encode_cursor(task: Task) -> str:
    text = f"{task.created_at.isoformat()}|{task.id}"
    return base64.urlsafe_b64encode(text.encode()).decode()


def _decode_cursor(cursor: str) -> TaskPosition:
    try:
        created_at, task_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        position = TaskPosition(datetime.fromisoformat(created_at), UUID(task_id))
        if position.created_at.tzinfo is None:
            raise ValueError("Cursor time has no timezone")
        return position
    except (ValueError, binascii.Error) as exc:
        raise ApiError(400, "CURSOR_INVALID", "This page link is not valid") from exc

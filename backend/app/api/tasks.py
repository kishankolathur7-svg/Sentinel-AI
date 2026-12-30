from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query

from app.api.dependencies import CurrentAI, Repos, Runner, TraceId
from app.api.pagination import decode_cursor, encode_cursor
from app.auth.dependencies import User
from app.core.audit import new_audit_event
from app.core.errors import ApiError, not_found
from app.core.repositories import IdempotencyConflictError, ListPosition
from app.safety.safety_pipeline import safety_pipeline
from app.schemas.audit import AuditEvent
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
    """Check and start a task. It answers at once; ask for the task again to see how far it is."""
    if body.document_id and repos.documents.get(body.document_id, owner_id=user.id) is None:
        raise not_found("Document")

    safety_result = safety_pipeline.check_input(body.request)

    if not safety_result.allowed:
        repos.audit.add(
            new_audit_event(
                "safety.input_blocked",
                actor_id=user.id,
                trace_id=trace_id,
                document_id=body.document_id,
                details={
                    "risk_level": safety_result.risk_level.value,
                    "violations": safety_result.violations,
                },
            )
        )

        raise ApiError(
            422,
            "SAFETY_INPUT_BLOCKED",
            "A safety check stopped your request, so the AI did not see it. Remove private details "
            "such as phone, card or ID numbers, and any text that tells the AI to ignore its "
            "rules. Then try again.",
        )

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

    # Saved together with the task, so that neither exists without the other.
    events = [
        new_audit_event(
            event_type,
            actor_id=user.id,
            trace_id=trace_id,
            task_id=task.id,
            document_id=task.document_id,
            details=details,
        )
        for event_type, details in (
            ("task.created", {"status": task.status.value}),
            ("safety.input_passed", {"risk_level": safety_result.risk_level.value}),
        )
    ]
    try:
        task, was_created = repos.tasks.create(task, idempotency_key, events=events)
    except IdempotencyConflictError as exc:
        raise ApiError(
            409,
            "IDEMPOTENCY_CONFLICT",
            "This Idempotency-Key was already used for a different task",
        ) from exc

    if was_created:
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

    tasks = repos.tasks.list(
        user.id,
        status=status,
        after=after,
        limit=limit + 1,
    )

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


@router.get("/{task_id}/audit")
def get_task_audit(task_id: UUID, user: User, repos: Repos) -> list[AuditEvent]:
    """Everything that happened to one of your tasks, oldest first."""
    if repos.tasks.get(task_id, owner_id=user.id) is None:
        raise not_found("Task")
    return repos.audit.list_for_task(task_id)

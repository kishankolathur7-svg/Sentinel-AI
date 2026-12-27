import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core import interfaces, mocks
from app.schemas.audit import AuditEvent
from app.schemas.common import utc_now
from app.schemas.error import ErrorDetail, ErrorResponse
from app.schemas.task import Task, TaskCreate, TaskStatus


def task_fields(**changes):
    now = utc_now()
    fields = {
        "id": uuid4(),
        "owner_id": uuid4(),
        "document_id": None,
        "request": "Summarise this file",
        "status": TaskStatus.QUEUED,
        "intent": None,
        "result": None,
        "error": None,
        "is_mock": True,
        "trace_id": "trace",
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }
    return fields | changes


def test_task_has_exactly_the_agreed_states():
    assert {status.value for status in TaskStatus} == {
        "QUEUED",
        "RUNNING",
        "WAITING_APPROVAL",
        "CANCEL_REQUESTED",
        "SUCCEEDED",
        "FAILED",
        "CANCELLED",
    }


def test_timestamps_become_utc_iso_8601():
    india = timezone(timedelta(hours=5, minutes=30))
    task = Task(**task_fields(created_at=datetime(2026, 1, 31, 15, 0, tzinfo=india)))
    assert json.loads(task.model_dump_json())["created_at"] == "2026-01-31T09:30:00Z"


def test_timestamp_without_timezone_is_rejected():
    with pytest.raises(ValidationError):
        Task(**task_fields(created_at=datetime(2026, 1, 31)))


def test_nullable_fields_stay_visible_and_must_be_given():
    assert json.loads(Task(**task_fields()).model_dump_json())["result"] is None
    fields = task_fields()
    del fields["result"]
    with pytest.raises(ValidationError):
        Task(**fields)


@pytest.mark.parametrize("text", ["", "   ", "x" * 4001])
def test_request_text_must_be_1_to_4000_characters(text):
    with pytest.raises(ValidationError):
        TaskCreate(request=text)


def test_user_cannot_send_an_owner():
    with pytest.raises(ValidationError):
        TaskCreate(request="hello", owner_id=uuid4())


def test_error_format():
    error = ErrorResponse(
        error=ErrorDetail(code="NOT_FOUND", message="Not here", trace_id="t", retryable=False)
    )
    assert error.model_dump() == {
        "error": {"code": "NOT_FOUND", "message": "Not here", "trace_id": "t", "retryable": False}
    }


def test_audit_event_ids_must_be_uuids():
    with pytest.raises(ValidationError):
        AuditEvent(
            id="not-a-uuid",
            actor_id=None,
            task_id=None,
            document_id=None,
            event_type="task.created",
            details={},
            trace_id="t",
            created_at=utc_now(),
            previous_hash=None,
            event_hash=None,
        )


def test_mocks_match_the_interfaces_and_are_safe():
    task = Task(**task_fields())
    llm: interfaces.LLMGateway = mocks.MockLLMGateway()
    policy: interfaces.PolicyEngine = mocks.MockPolicyEngine()
    evaluator: interfaces.OutputEvaluator = mocks.MockOutputEvaluator()
    agent: interfaces.AgentRunner = mocks.MockAgentRunner()
    call = interfaces.ToolCall(task_id=task.id, tool_name="read_csv", arguments={})

    assert llm.generate("hi").is_mock
    assert policy.check(call).outcome == interfaces.PolicyOutcome.DENY
    assert not evaluator.evaluate(task, {}).passed
    assert agent.run(task, None)["is_mock"]

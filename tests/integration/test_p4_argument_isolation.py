"""Regression tests for runtime tool argument isolation."""

from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.auth.models import CurrentUser, Role
from app.core.interfaces import ToolCall
from app.safety.runtime_guard import RuntimeGuard, RuntimeSafetyError
from app.schemas.task import Task, TaskStatus


@pytest.fixture
def runtime_guard():
    owner_id = uuid4()

    from datetime import UTC, datetime

    now = datetime.now(UTC)

    task = Task(
        id=uuid4(),
        owner_id=owner_id,
        document_id=None,
        request="Generate a revenue report",
        status=TaskStatus.RUNNING,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id=str(uuid4()),
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    return RuntimeGuard(
        user=CurrentUser(id=owner_id, role=Role.USER),
        task=task,
        audit_repository=Mock(spec=["add"]),
    )


def make_tool_call(guard):
    return ToolCall(
        task_id=guard.task.id,
        tool_name="read_data",
        arguments={
            "query": "Revenue",
            "filters": {"department": "sales"},
        },
    )


def test_direct_argument_mutation_blocked(runtime_guard):
    call = make_tool_call(runtime_guard)
    executor = Mock()

    def authorize(candidate):
        candidate.arguments["query"] = "Modified resource"
        return True

    with pytest.raises(RuntimeSafetyError, match="modified"):
        runtime_guard.execute_tool(
            call,
            executor=executor,
            authorize_resources=authorize,
        )

    executor.assert_not_called()
    assert call.arguments["query"] == "Revenue"


def test_nested_argument_mutation_blocked(runtime_guard):
    call = make_tool_call(runtime_guard)
    executor = Mock()

    def authorize(candidate):
        candidate.arguments["filters"]["department"] = "finance"
        return True

    with pytest.raises(RuntimeSafetyError, match="modified"):
        runtime_guard.execute_tool(
            call,
            executor=executor,
            authorize_resources=authorize,
        )

    executor.assert_not_called()
    assert call.arguments["filters"]["department"] == "sales"


def test_unchanged_arguments_execute(runtime_guard):
    call = make_tool_call(runtime_guard)

    executor = Mock(return_value={"answer": "Revenue increased."})

    result = runtime_guard.execute_tool(
        call,
        executor=executor,
        authorize_resources=lambda candidate: True,
    )

    executor.assert_called_once_with(
        {
            "query": "Revenue",
            "filters": {"department": "sales"},
        }
    )

    assert result == {"answer": "Revenue increased."}


def test_executor_cannot_mutate_original_call(runtime_guard):
    call = make_tool_call(runtime_guard)

    def execute(arguments):
        arguments["filters"]["department"] = "finance"
        return {"answer": "Revenue increased."}

    runtime_guard.execute_tool(
        call,
        executor=execute,
        authorize_resources=lambda candidate: True,
    )

    assert call.arguments["filters"]["department"] == "sales"


def test_authorization_cannot_change_tool_name(runtime_guard):
    call = make_tool_call(runtime_guard)
    executor = Mock()

    def authorize(candidate):
        candidate.tool_name = "delete_record"
        return True

    with pytest.raises(RuntimeSafetyError):
        runtime_guard.execute_tool(
            call,
            executor=executor,
            authorize_resources=authorize,
        )

    executor.assert_not_called()
    assert call.tool_name == "read_data"

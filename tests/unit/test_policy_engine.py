from uuid import uuid4

import pytest

from app.auth.models import Role
from app.core.interfaces import PolicyOutcome, ToolCall
from app.safety.policy_engine import ExecutionContext, SentinelPolicyEngine


@pytest.fixture
def context():
    actor_id = uuid4()

    return ExecutionContext(
        actor_id=actor_id,
        role=Role.USER,
        task_id=uuid4(),
        task_owner_id=actor_id,
    )


@pytest.mark.parametrize(
    "tool_name",
    ["read_data", "generate_report"],
)
def test_allowed_tool(context, tool_name):
    engine = SentinelPolicyEngine(context)

    call = ToolCall(
        task_id=context.task_id,
        tool_name=tool_name,
        arguments={},
    )

    decision = engine.check(call)

    assert decision.outcome == PolicyOutcome.ALLOW


@pytest.mark.parametrize(
    "tool_name",
    [
        "unknown_tool",
        "delete_record",
        "manage_users",
        "update_record",
        "approve_request",
    ],
)
def test_denied_tool(context, tool_name):
    engine = SentinelPolicyEngine(context)

    call = ToolCall(
        task_id=context.task_id,
        tool_name=tool_name,
        arguments={},
    )

    decision = engine.check(call)

    assert decision.outcome == PolicyOutcome.DENY


def test_wrong_task(context):
    engine = SentinelPolicyEngine(context)

    call = ToolCall(
        task_id=uuid4(),
        tool_name="read_data",
        arguments={},
    )

    decision = engine.check(call)

    assert decision.outcome == PolicyOutcome.DENY


def test_wrong_owner():
    context = ExecutionContext(
        actor_id=uuid4(),
        role=Role.USER,
        task_id=uuid4(),
        task_owner_id=uuid4(),
    )

    engine = SentinelPolicyEngine(context)

    call = ToolCall(
        task_id=context.task_id,
        tool_name="read_data",
        arguments={},
    )

    decision = engine.check(call)

    assert decision.outcome == PolicyOutcome.DENY


def test_role_spoofing_does_not_grant_access(context):
    engine = SentinelPolicyEngine(context)

    call = ToolCall(
        task_id=context.task_id,
        tool_name="delete_record",
        arguments={"role": "admin"},
    )

    decision = engine.check(call)

    assert decision.outcome == PolicyOutcome.DENY


def test_admin_cannot_execute_unregistered_tool():
    actor_id = uuid4()

    context = ExecutionContext(
        actor_id=actor_id,
        role=Role.ADMIN,
        task_id=uuid4(),
        task_owner_id=actor_id,
    )

    engine = SentinelPolicyEngine(context)

    call = ToolCall(
        task_id=context.task_id,
        tool_name="delete_record",
        arguments={},
    )

    assert engine.check(call).outcome == PolicyOutcome.DENY


def test_admin_cannot_bypass_task_ownership():
    context = ExecutionContext(
        actor_id=uuid4(),
        role=Role.ADMIN,
        task_id=uuid4(),
        task_owner_id=uuid4(),
    )

    engine = SentinelPolicyEngine(context)

    call = ToolCall(
        task_id=context.task_id,
        tool_name="read_data",
        arguments={},
    )

    assert engine.check(call).outcome == PolicyOutcome.DENY

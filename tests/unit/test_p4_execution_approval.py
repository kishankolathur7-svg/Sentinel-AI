from dataclasses import FrozenInstanceError
from uuid import uuid4

import pytest

from app.safety.approval_security import canonical_argument_hash
from app.safety.execution_approval import ExecutionApproval


@pytest.mark.parametrize(
    "arguments",
    [
        {1: "value"},
        {"nested": {1: "value"}},
        {"tuple": (1, 2)},
        {"set": {1, 2}},
        {"number": float("nan")},
        {"number": float("inf")},
        {"bytes": b"data"},
    ],
)
def test_invalid_arguments_are_rejected(arguments):
    with pytest.raises(ValueError):
        canonical_argument_hash(arguments)


def test_canonical_hash_is_order_independent():
    assert canonical_argument_hash({"a": 1, "b": 2}) == canonical_argument_hash({"b": 2, "a": 1})


def test_modified_arguments_change_hash():
    assert canonical_argument_hash({"amount": 100}) != canonical_argument_hash({"amount": 200})


def test_execution_binding_is_immutable():
    approval = ExecutionApproval(
        approval_id=uuid4(),
        actor_id=uuid4(),
        task_id=uuid4(),
        step_id=uuid4(),
        tool_name="generate_report",
        argument_hash=canonical_argument_hash({"amount": 100}),
    )

    with pytest.raises(FrozenInstanceError):
        approval.step_id = uuid4()

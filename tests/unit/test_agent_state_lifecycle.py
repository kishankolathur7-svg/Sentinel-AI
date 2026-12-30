import json

import pytest

from app.agents.state import AgentState, TaskStatus, from_shared_status, to_shared_status
from app.schemas.task import TaskStatus as SharedTaskStatus


def test_shared_status_mapping():
    assert to_shared_status(TaskStatus.PENDING) == SharedTaskStatus.QUEUED
    assert to_shared_status(TaskStatus.RUNNING) == SharedTaskStatus.RUNNING
    assert to_shared_status(TaskStatus.COMPLETED) == SharedTaskStatus.SUCCEEDED
    assert to_shared_status(TaskStatus.FAILED) == SharedTaskStatus.FAILED

    assert from_shared_status(SharedTaskStatus.QUEUED) == TaskStatus.PENDING
    assert from_shared_status(SharedTaskStatus.RUNNING) == TaskStatus.RUNNING
    assert from_shared_status(SharedTaskStatus.WAITING_APPROVAL) == TaskStatus.RUNNING
    assert from_shared_status(SharedTaskStatus.CANCEL_REQUESTED) == TaskStatus.RUNNING
    assert from_shared_status(SharedTaskStatus.SUCCEEDED) == TaskStatus.COMPLETED
    assert from_shared_status(SharedTaskStatus.FAILED) == TaskStatus.FAILED
    assert from_shared_status(SharedTaskStatus.CANCELLED) == TaskStatus.FAILED


def test_checkpoint_round_trip_is_json_serializable():
    state = AgentState(
        task_id="task-123",
        task_description="Analyze sales.csv",
        trace_id="trace-xyz",
        document_id="doc-456",
        max_steps=5,
    )
    state.update_status(TaskStatus.RUNNING)
    state.record_step_execution("1:validate_document")
    state.mark_tool_executed("abc123")
    state.complete_step("1:validate_document")
    state.request_approval({"tool_name": "task_processor", "input_hash": "def456"})

    checkpoint = state.to_checkpoint()
    serialized = json.dumps(checkpoint)
    restored = AgentState.from_checkpoint(json.loads(serialized))

    assert restored.task_id == "task-123"
    assert restored.trace_id == "trace-xyz"
    assert restored.document_id == "doc-456"
    assert restored.status == TaskStatus.RUNNING
    assert restored.shared_status == SharedTaskStatus.WAITING_APPROVAL
    assert restored.completed_steps == ["1:validate_document"]
    assert restored.executed_call_hashes == ["abc123"]
    assert restored.pending_approval == {"tool_name": "task_processor", "input_hash": "def456"}
    assert restored.step_count == 1
    assert restored.checkpoint_version == 1


def test_max_step_limit_enforced():
    state = AgentState(task_id="t1", task_description="Loop test", max_steps=2)
    state.update_status(TaskStatus.RUNNING)
    state.record_step_execution("1:a")
    state.record_step_execution("2:b")

    with pytest.raises(RuntimeError, match="Maximum execution step limit"):
        state.record_step_execution("3:c")


def test_approval_pause_and_resume():
    state = AgentState(task_id="t1", task_description="Approval test")
    with pytest.raises(ValueError, match="while task is running"):
        state.request_approval({"tool_name": "x"})

    state.update_status(TaskStatus.RUNNING)
    state.request_approval({"tool_name": "x", "input_hash": "h"})
    assert state.to_shared_status() == SharedTaskStatus.WAITING_APPROVAL

    state.resume_from_approval()
    assert state.to_shared_status() == SharedTaskStatus.RUNNING
    assert state.pending_approval is None

    with pytest.raises(ValueError, match="not waiting for approval"):
        state.resume_from_approval()


def test_cancellation_cannot_be_retried():
    state = AgentState(task_id="t1", task_description="Cancel test")
    state.update_status(TaskStatus.RUNNING)
    state.request_cancel()
    assert state.to_shared_status() == SharedTaskStatus.CANCEL_REQUESTED

    state.mark_cancelled("Stopped by user")
    assert state.status == TaskStatus.FAILED
    assert state.to_shared_status() == SharedTaskStatus.CANCELLED
    assert state.pending_approval is None

    with pytest.raises(ValueError, match="Cancelled tasks cannot be retried"):
        state.retry()

from uuid import uuid4

import pytest

from app.evaluation.output_evaluator import SentinelOutputEvaluator
from app.safety.config import safety_config
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus


@pytest.fixture
def task():
    now = utc_now()

    return Task(
        id=uuid4(),
        owner_id=uuid4(),
        document_id=None,
        request="Generate a report",
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id=str(uuid4()),
        created_at=now,
        updated_at=now,
        completed_at=None,
    )


@pytest.fixture
def evaluator():
    return SentinelOutputEvaluator()


def test_valid_output(task, evaluator):
    result = evaluator.evaluate(
        task,
        {"answer": "Report generated successfully."},
    )

    assert result.passed is True
    assert result.reasons == []


@pytest.mark.parametrize(
    "output",
    [None, [], "invalid", 123],
)
def test_invalid_output_type(task, evaluator, output):
    result = evaluator.evaluate(task, output)

    assert result.passed is False
    assert "invalid_output_type" in result.reasons


def test_empty_output(task, evaluator):
    result = evaluator.evaluate(task, {})

    assert result.passed is False
    assert "empty_output" in result.reasons


@pytest.mark.parametrize(
    "output",
    [
        {"status": "success"},
        {"answer": ""},
        {"answer": "   "},
        {"answer": None},
        {"answer": 123},
    ],
)
def test_invalid_answer(task, evaluator, output):
    result = evaluator.evaluate(task, output)

    assert result.passed is False
    assert "missing_or_invalid_answer" in result.reasons


def test_sensitive_answer(task, evaluator):
    result = evaluator.evaluate(
        task,
        {"answer": "Email: example@example.com"},
    )

    assert result.passed is False


def test_sensitive_nested_output(task, evaluator):
    result = evaluator.evaluate(
        task,
        {
            "answer": "Report completed.",
            "metadata": {
                "contact": "example@example.com",
            },
        },
    )

    assert result.passed is False


def test_non_serializable_output(task, evaluator):
    result = evaluator.evaluate(
        task,
        {
            "answer": "Report completed.",
            "invalid": object(),
        },
    )

    assert result.passed is False
    assert "invalid_output_structure" in result.reasons


@pytest.mark.parametrize(
    "score",
    [float("nan"), float("inf"), float("-inf")],
)
def test_non_finite_output(task, evaluator, score):
    result = evaluator.evaluate(
        task,
        {
            "answer": "Report completed.",
            "score": score,
        },
    )

    assert result.passed is False


def test_oversized_output(task, evaluator):
    result = evaluator.evaluate(
        task,
        {"answer": "a" * (safety_config.max_output_length + 1)},
    )

    assert result.passed is False
    assert "output_too_long" in result.reasons


def test_invalid_task(evaluator):
    result = evaluator.evaluate(
        None,
        {"answer": "Report completed."},
    )

    assert result.passed is False
    assert "invalid_task" in result.reasons


def test_circular_output(task, evaluator):
    output = {"answer": "Report completed."}
    output["metadata"] = output

    result = evaluator.evaluate(task, output)

    assert result.passed is False
    assert "invalid_output_structure" in result.reasons

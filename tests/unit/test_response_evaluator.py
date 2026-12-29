
import pytest

from backend.app.evaluation.evaluator import (
    EvaluationMode,
    EvaluationConfig,
    EvaluationResult,
    ResponseEvaluator,
    response_evaluator,
)


def test_default_configuration():

    config = EvaluationConfig()

    assert config.mode == EvaluationMode.TOKEN_F1

    assert config.min_f1_score == 0.80


@pytest.mark.parametrize("value", [
    0.1,
    0.5,
    0.8,
    1.0,
])
def test_valid_threshold(value):

    config = EvaluationConfig(
        min_f1_score=value
    )

    assert config.min_f1_score == value


@pytest.mark.parametrize("value", [
    0,
    -0.1,
    1.1,
    float("inf"),
    float("-inf"),
    float("nan"),
    True,
    "0.8",
    None,
])
def test_invalid_threshold(value):

    with pytest.raises(ValueError):

        EvaluationConfig(
            min_f1_score=value
        )


def test_invalid_mode():

    with pytest.raises(ValueError):

        EvaluationConfig(
            mode="unknown"
        )


def test_perfect_response():

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "New Delhi",
        "New Delhi",
    )

    assert isinstance(
        result,
        EvaluationResult,
    )

    assert result.passed is True

    assert result.metrics.f1_score == 1.0

    assert result.safety_result.allowed is True


def test_partial_response_passes():

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "Python is a programming language",
        "Python is a popular programming language",
    )

    assert result.passed is True

    assert result.metrics.f1_score == pytest.approx(
        10 / 11
    )


def test_incorrect_response():

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "New Delhi",
        "Mumbai",
    )

    assert result.passed is False

    assert result.metrics.f1_score == 0.0


def test_strict_exact_match_success():

    evaluator = ResponseEvaluator(
        EvaluationConfig(
            mode=EvaluationMode.EXACT_MATCH
        )
    )

    result = evaluator.evaluate(
        "New Delhi",
        "  NEW DELHI  ",
    )

    assert result.passed is True

    assert result.metrics.exact_match == 1.0


def test_strict_exact_match_failure():

    evaluator = ResponseEvaluator(
        EvaluationConfig(
            mode=EvaluationMode.EXACT_MATCH
        )
    )

    result = evaluator.evaluate(
        "New Delhi",
        "The capital is New Delhi",
    )

    assert result.passed is False

    assert result.metrics.exact_match == 0.0


def test_threshold_boundary():

    evaluator = ResponseEvaluator(
        EvaluationConfig(
            min_f1_score=0.8
        )
    )

    result = evaluator.evaluate(
        "Python AI",
        "Python AI programming",
    )

    assert result.metrics.f1_score == pytest.approx(
        0.8
    )

    assert result.passed is True


def test_custom_threshold_failure():

    evaluator = ResponseEvaluator(
        EvaluationConfig(
            min_f1_score=0.95
        )
    )

    result = evaluator.evaluate(
        "Python is a programming language",
        "Python is a popular programming language",
    )

    assert result.passed is False


@pytest.mark.parametrize("actual", [
    "",
    "   ",
    None,
    123,
    [],
    {},
])
def test_invalid_actual_response(actual):

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "New Delhi",
        actual,
    )

    assert result.passed is False

    assert result.metrics is None

    assert result.safety_result.allowed is False


def test_sensitive_response_rejected():

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "Report generated",
        "password=Example123",
    )

    assert result.passed is False

    assert result.metrics is None

    assert "output_sensitive_password" in (
        result.safety_result.violations
    )


def test_safety_overrides_exact_match():

    evaluator = ResponseEvaluator(
        EvaluationConfig(
            mode=EvaluationMode.EXACT_MATCH
        )
    )

    result = evaluator.evaluate(
        "password=Example123",
        "password=Example123",
    )

    assert result.passed is False

    assert result.metrics is None


@pytest.mark.parametrize("expected", [
    "",
    "   ",
    "!!!",
])
def test_empty_expected_answer(expected):

    evaluator = ResponseEvaluator()

    with pytest.raises(ValueError):

        evaluator.evaluate(
            expected,
            "Valid response",
        )


@pytest.mark.parametrize("expected", [
    None,
    123,
    [],
    {},
])
def test_invalid_expected_type(expected):

    evaluator = ResponseEvaluator()

    with pytest.raises(TypeError):

        evaluator.evaluate(
            expected,
            "Valid response",
        )


def test_safety_failure_skips_metrics(
    monkeypatch,
):

    def unexpected_metrics(*args, **kwargs):

        pytest.fail(
            "Metrics should not run "
            "after safety failure"
        )

    monkeypatch.setattr(
        "backend.app.evaluation.evaluator."
        "calculate_metrics",
        unexpected_metrics,
    )

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "Valid answer",
        "",
    )

    assert result.passed is False

    assert result.metrics is None


def test_result_mode():

    evaluator = ResponseEvaluator(
        EvaluationConfig(
            mode=EvaluationMode.EXACT_MATCH
        )
    )

    result = evaluator.evaluate(
        "Python",
        "Python",
    )

    assert result.mode == EvaluationMode.EXACT_MATCH


def test_success_reason():

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "Python",
        "Python",
    )

    assert result.reason == (
        "Evaluation criteria satisfied"
    )


def test_failure_reason():

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "Python",
        "Java",
    )

    assert result.reason == (
        "Evaluation criteria not satisfied"
    )


def test_safety_failure_reason():

    evaluator = ResponseEvaluator()

    result = evaluator.evaluate(
        "Python",
        "",
    )

    assert result.reason == (
        "Output safety validation failed"
    )


def test_shared_evaluator_instance():

    assert isinstance(
        response_evaluator,
        ResponseEvaluator,
    )

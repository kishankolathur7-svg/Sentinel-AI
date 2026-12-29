import pytest
from backend.app.evaluation.metrics import (
    EvaluationMetrics,
    calculate_metrics,
    exact_match,
    normalize_text,
    token_overlap,
    tokenize,
)


def test_normalize_case():

    assert normalize_text("PYTHON") == "python"


def test_normalize_whitespace():

    assert normalize_text("  Python   is   powerful  ") == "python is powerful"


def test_normalize_unicode():

    assert normalize_text("Ｐｙｔｈｏｎ") == "python"


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        [],
        {},
    ],
)
def test_invalid_input(value):

    with pytest.raises(TypeError):
        normalize_text(value)


def test_tokenization():

    assert tokenize("Python is powerful!") == [
        "python",
        "is",
        "powerful",
    ]


def test_numeric_tokens():

    assert tokenize("Python 3") == [
        "python",
        "3",
    ]


def test_empty_tokenization():

    assert tokenize("") == []


@pytest.mark.parametrize(
    "expected, actual",
    [
        ("Python", "Python"),
        ("Python", "PYTHON"),
        ("New Delhi", "  new   delhi "),
    ],
)
def test_exact_match_success(
    expected,
    actual,
):

    assert (
        exact_match(
            expected,
            actual,
        )
        == 1.0
    )


def test_exact_match_failure():

    assert (
        exact_match(
            "Python",
            "Java",
        )
        == 0.0
    )


def test_exact_match_empty():

    assert (
        exact_match(
            "",
            "",
        )
        == 0.0
    )


def test_perfect_token_overlap():

    precision, recall, f1 = token_overlap(
        "Python is powerful",
        "Python is powerful",
    )

    assert precision == 1.0
    assert recall == 1.0
    assert f1 == 1.0


def test_partial_token_overlap():

    precision, recall, f1 = token_overlap(
        "Python is a programming language",
        "Python is a popular programming language",
    )

    assert precision == pytest.approx(5 / 6)

    assert recall == 1.0

    assert f1 == pytest.approx(10 / 11)


def test_no_token_overlap():

    result = token_overlap(
        "Python",
        "Java",
    )

    assert result == (
        0.0,
        0.0,
        0.0,
    )


def test_repeated_tokens():

    precision, recall, f1 = token_overlap(
        "Python AI",
        "Python Python Python AI",
    )

    assert precision == 0.5

    assert recall == 1.0

    assert f1 == pytest.approx(2 / 3)


def test_missing_expected_tokens():

    precision, recall, f1 = token_overlap(
        "Python is a programming language",
        "Python",
    )

    assert precision == 1.0

    assert recall == 0.2

    assert f1 == pytest.approx(1 / 3)


@pytest.mark.parametrize(
    "expected, actual",
    [
        ("Python", ""),
        ("", "Python"),
        ("", ""),
        ("Python", "!!!"),
    ],
)
def test_empty_token_overlap(
    expected,
    actual,
):

    assert token_overlap(
        expected,
        actual,
    ) == (
        0.0,
        0.0,
        0.0,
    )


def test_punctuation_in_token_overlap():

    precision, recall, f1 = token_overlap(
        "Hello world",
        "Hello, world!",
    )

    assert precision == 1.0
    assert recall == 1.0
    assert f1 == 1.0


def test_word_order_difference():

    result = calculate_metrics(
        "Python is powerful",
        "powerful is Python",
    )

    assert result.exact_match == 0.0

    assert result.f1_score == 1.0


def test_calculate_metrics():

    result = calculate_metrics(
        "New Delhi",
        "new delhi",
    )

    assert isinstance(
        result,
        EvaluationMetrics,
    )

    assert result.exact_match == 1.0

    assert result.precision == 1.0

    assert result.recall == 1.0

    assert result.f1_score == 1.0


@pytest.mark.parametrize(
    "expected, actual",
    [
        ("Python", "Python"),
        ("Python", "Java"),
        ("Python AI", "Python"),
        ("", ""),
    ],
)
def test_metric_score_range(
    expected,
    actual,
):

    result = calculate_metrics(
        expected,
        actual,
    )

    scores = [
        result.exact_match,
        result.precision,
        result.recall,
        result.f1_score,
    ]

    assert all(0.0 <= score <= 1.0 for score in scores)


def test_calculate_metrics_invalid_input():

    with pytest.raises(TypeError):
        calculate_metrics(
            "Python",
            None,
        )

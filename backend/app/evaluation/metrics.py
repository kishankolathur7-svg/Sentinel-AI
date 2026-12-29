
import re
import unicodedata

from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class EvaluationMetrics:

    exact_match: float
    precision: float
    recall: float
    f1_score: float


def normalize_text(text: str) -> str:

    if not isinstance(text, str):

        raise TypeError(
            "Evaluation input must be a string"
        )

    text = unicodedata.normalize(
        "NFKC",
        text,
    )

    text = text.casefold()

    text = " ".join(text.split())

    return text


def tokenize(text: str) -> list[str]:

    normalized = normalize_text(text)

    return re.findall(
        r"\w+",
        normalized,
    )


def exact_match(
    expected: str,
    actual: str,
) -> float:

    expected_normalized = normalize_text(
        expected
    )

    actual_normalized = normalize_text(
        actual
    )

    if not expected_normalized:
        return 0.0

    return float(
        expected_normalized == actual_normalized
    )


def token_overlap(
    expected: str,
    actual: str,
) -> tuple[float, float, float]:

    expected_tokens = tokenize(expected)

    actual_tokens = tokenize(actual)

    if not expected_tokens or not actual_tokens:

        return 0.0, 0.0, 0.0

    expected_counts = Counter(
        expected_tokens
    )

    actual_counts = Counter(
        actual_tokens
    )

    common_tokens = (
        expected_counts & actual_counts
    )

    matching_count = sum(
        common_tokens.values()
    )

    precision = (
        matching_count / len(actual_tokens)
    )

    recall = (
        matching_count / len(expected_tokens)
    )

    if precision + recall == 0:

        f1_score = 0.0

    else:

        f1_score = (
            2 * precision * recall
            / (precision + recall)
        )

    return precision, recall, f1_score


def calculate_metrics(
    expected: str,
    actual: str,
) -> EvaluationMetrics:

    match_score = exact_match(
        expected,
        actual,
    )

    precision, recall, f1_score = (
        token_overlap(
            expected,
            actual,
        )
    )

    return EvaluationMetrics(
        exact_match=match_score,
        precision=precision,
        recall=recall,
        f1_score=f1_score,
    )

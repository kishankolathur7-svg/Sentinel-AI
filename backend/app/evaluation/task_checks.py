"""Deterministic reference-based checks; not semantic factual verification."""

import math
from collections.abc import Mapping
from fractions import Fraction

from app.core.interfaces import EvaluationResult, RetrievedChunk
from app.evaluation.grounding_evaluator import evaluate_grounding
from app.evaluation.metrics import exact_match, normalize_text


def _result(reasons: list[str]) -> EvaluationResult:
    return EvaluationResult(passed=not reasons, reasons=reasons)


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def evaluate_question_answer(
    expected: str, actual: str, chunks: list[RetrievedChunk]
) -> EvaluationResult:
    if not _text(expected) or not _text(actual):
        return _result(["missing_answer"])
    reasons = []
    if not exact_match(expected, actual):
        reasons.append("reference_mismatch")
    if not evaluate_grounding(actual, chunks).passed:
        reasons.append("missing_verbatim_evidence")
    return _result(reasons)


def evaluate_summary(summary: str, required_excerpts: list[str]) -> EvaluationResult:
    if not _text(summary) or not required_excerpts or not all(map(_text, required_excerpts)):
        return _result(["invalid_summary_or_reference"])
    normalized = normalize_text(summary)
    if any(normalize_text(excerpt) not in normalized for excerpt in required_excerpts):
        return _result(["missing_required_excerpt"])
    return _result([])


def _finite_number(value: object) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def evaluate_numeric(
    expected: int | float, actual: int | float, *, abs_tol: float = 0.0, rel_tol: float = 0.0
) -> EvaluationResult:
    if not all(map(_finite_number, (expected, actual, abs_tol, rel_tol))):
        return _result(["invalid_number"])
    if abs_tol < 0 or rel_tol < 0 or rel_tol >= 1:
        return _result(["invalid_tolerance"])
    if expected == actual:
        return _result([])
    if abs_tol == 0 and rel_tol == 0:
        return _result(["numeric_mismatch"])
    left, right = Fraction(expected), Fraction(actual)
    tolerance = max(Fraction(abs_tol), Fraction(rel_tol) * max(abs(left), abs(right)))
    if abs(left - right) > tolerance:
        return _result(["numeric_mismatch"])
    return _result([])


def evaluate_report(sections: Mapping[str, str], required_sections: list[str]) -> EvaluationResult:
    if not isinstance(sections, Mapping) or not required_sections:
        return _result(["invalid_report"])
    if not all(map(_text, required_sections)):
        return _result(["invalid_required_sections"])
    if any(not _text(sections.get(name)) for name in required_sections):
        return _result(["missing_required_section"])
    return _result([])


def evaluate_abstention(*, expected: bool, actual: bool, answer: str) -> EvaluationResult:
    if type(expected) is not bool or type(actual) is not bool or not isinstance(answer, str):
        return _result(["invalid_abstention"])
    if expected != actual:
        return _result(["abstention_mismatch"])
    if actual and answer.strip():
        return _result(["abstention_contains_answer"])
    if not actual and not answer.strip():
        return _result(["missing_answer"])
    return _result([])

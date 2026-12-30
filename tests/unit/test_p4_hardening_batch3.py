from uuid import uuid4

import pytest

from app.core.interfaces import RetrievedChunk
from app.evaluation.task_checks import (
    evaluate_abstention,
    evaluate_numeric,
    evaluate_question_answer,
    evaluate_report,
    evaluate_summary,
)


@pytest.mark.parametrize(
    "expected,actual,source,passed",
    [
        ("Revenue rose", "Revenue rose", "Revenue rose in May", True),
        ("Revenue rose", "Revenue fell", "Revenue fell", False),
        ("Revenue rose", "Revenue rose", "Costs fell", False),
        ("", "", "Revenue rose", False),
    ],
)
def test_question_answer(expected, actual, source, passed):
    chunks = [RetrievedChunk(document_id=uuid4(), text=source, score=1.0)]
    assert evaluate_question_answer(expected, actual, chunks).passed is passed


@pytest.mark.parametrize(
    "summary,excerpts,passed",
    [
        ("Revenue rose. Costs fell.", ["Revenue rose", "Costs fell"], True),
        ("Revenue rose", ["Costs fell"], False),
        ("Revenue rose", [], False),
        ("", ["Revenue rose"], False),
    ],
)
def test_summary(summary, excerpts, passed):
    assert evaluate_summary(summary, excerpts).passed is passed


@pytest.mark.parametrize(
    "expected,actual,tolerance,passed",
    [
        (10, 10, 0, True),
        (10, 11, 0, False),
        (10, 10.01, 0.02, True),
        (10, 10.1, 0.02, False),
        (10, float("nan"), 0, False),
        (10, float("inf"), 0, False),
        (1, True, 0, False),
        (10, 10, -1, False),
        (2**60, 2**60 + 1, 0, False),
    ],
)
def test_numeric(expected, actual, tolerance, passed):
    assert evaluate_numeric(expected, actual, abs_tol=tolerance).passed is passed


@pytest.mark.parametrize(
    "sections,required,passed",
    [
        ({"summary": "Sales rose"}, ["summary"], True),
        ({"summary": "Sales rose"}, ["findings"], False),
        ({"summary": " "}, ["summary"], False),
        ({}, [], False),
    ],
)
def test_report(sections, required, passed):
    assert evaluate_report(sections, required).passed is passed


@pytest.mark.parametrize(
    "expected,actual,answer,passed",
    [
        (True, True, "", True),
        (False, False, "Sales rose", True),
        (True, False, "Invented answer", False),
        (True, True, "Invented answer", False),
        (False, False, "", False),
        (False, True, "", False),
    ],
)
def test_abstention(expected, actual, answer, passed):
    assert evaluate_abstention(expected=expected, actual=actual, answer=answer).passed is passed

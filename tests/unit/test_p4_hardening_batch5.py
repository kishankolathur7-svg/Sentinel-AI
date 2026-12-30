import ssl
from urllib.error import URLError
from uuid import uuid4

import pytest

from app.core.interfaces import RetrievedChunk
from app.evaluation.task_checks import evaluate_numeric
from app.reliability.reliable_llm import map_provider_error
from app.safety.advanced_context import validate_advanced_context


@pytest.mark.parametrize("score", [0, -1, 2, float("nan"), float("inf"), True])
def test_invalid_score(score):
    chunk = RetrievedChunk(document_id=uuid4(), text="Sales rose", score=1.0)
    chunk = chunk.model_copy(update={"score": score})
    assert not validate_advanced_context([chunk]).allowed


def test_large_integer_tolerance():
    assert not evaluate_numeric(2**60, 2**60 + 1, abs_tol=0.5).passed
    assert evaluate_numeric(2**60, 2**60 + 1, abs_tol=1).passed


@pytest.mark.parametrize("wrapped", [False, True])
def test_tls_failure_not_retryable(wrapped):
    error = ssl.SSLError("fixture")
    assert not map_provider_error(URLError(error) if wrapped else error).retryable

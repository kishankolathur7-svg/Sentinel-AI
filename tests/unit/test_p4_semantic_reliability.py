"""Security and reliability tests for semantic verification."""

import json
from uuid import uuid4

import pytest

from app.core.interfaces import (
    EmbeddingResponse,
    LLMResponse,
    RetrievedChunk,
)
from app.rag.safe_workflow import (
    RAGSafetyError,
    _semantic_gateway,
    run_safe_rag_workflow,
)
from app.reliability.exceptions import OperationTimeoutError
from app.reliability.reliable_llm import ReliableLLMGateway

ANSWER = "January revenue was 15000 INR."


class FakeEmbedder:
    def embed(self, text):
        return EmbeddingResponse(
            vector=[1.0, 0.0],
            model="test-embedder",
            is_mock=False,
        )


class CountingGateway:
    def __init__(self, *, fail=False, mock=False):
        self.calls = 0
        self.fail = fail
        self.mock = mock

    def generate(self, prompt):
        self.calls += 1

        if self.fail:
            raise TimeoutError("Private provider information.")

        return LLMResponse(
            text=ANSWER,
            model="test-provider",
            is_mock=self.mock,
        )


def execute(events, *, gateway=None):
    document_id = uuid4()

    return run_safe_rag_workflow(
        query="What was January revenue?",
        embedder=FakeEmbedder(),
        llm=gateway or CountingGateway(),
        candidates=[
            (
                RetrievedChunk(
                    document_id=document_id,
                    text=ANSWER,
                    score=0.0,
                ),
                [1.0, 0.0],
            )
        ],
        authorized_document_ids={document_id},
        audit=lambda event, details: events.append((event, details)),
        require_semantic_grounding=True,
    )


def test_verification_gateway_disables_retry_and_fallback():
    primary = CountingGateway(fail=True)
    fallback = CountingGateway()

    configured = ReliableLLMGateway(
        primary,
        fallback=fallback,
        enable_retry=True,
        enable_fallback=True,
    )

    restricted = _semantic_gateway(configured)

    assert restricted.enable_retry is False
    assert restricted.enable_fallback is False

    with pytest.raises(OperationTimeoutError):
        restricted.generate("Verify evidence.")

    assert primary.calls == 1
    assert fallback.calls == 0

    # The original shared gateway must not be modified.
    assert configured.enable_retry is True
    assert configured.enable_fallback is True


def test_nested_gateway_cannot_restore_fallback():
    primary = CountingGateway(fail=True)
    fallback = CountingGateway()

    inner = ReliableLLMGateway(
        primary,
        fallback=fallback,
        enable_retry=True,
        enable_fallback=True,
    )

    outer = ReliableLLMGateway(
        inner,
        fallback=CountingGateway(),
        enable_retry=True,
        enable_fallback=True,
    )

    restricted = _semantic_gateway(outer)

    assert restricted.primary is primary

    with pytest.raises(OperationTimeoutError):
        restricted.generate("Verify evidence.")

    assert primary.calls == 1
    assert fallback.calls == 0
    assert outer.fallback.calls == 0


def test_cyclic_gateway_configuration_is_rejected():
    gateway = ReliableLLMGateway(CountingGateway())
    gateway.primary = gateway

    with pytest.raises(
        ValueError,
        match="Invalid verification gateway",
    ):
        _semantic_gateway(gateway)


def test_semantic_success_audit_order(monkeypatch):
    events = []

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        lambda *args: True,
    )

    result = execute(events)

    assert result.answer.text == ANSWER

    names = [name for name, _ in events]

    assert (
        names.index("safety.semantic_grounding_started")
        < names.index("safety.semantic_grounding_passed")
        < names.index("safety.rag_passed")
    )


@pytest.mark.parametrize(
    "verdict",
    [False, None, 1, "true", {}],
)
def test_invalid_verification_verdict_is_rejected(
    verdict,
    monkeypatch,
):
    events = []

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        lambda *args: verdict,
    )

    with pytest.raises(RAGSafetyError):
        execute(events)

    assert (
        "safety.semantic_grounding_failed",
        {"reason": "verification_rejected"},
    ) in events

    assert (
        "safety.rag_blocked",
        {"stage": "semantic_grounding"},
    ) in events

    names = [name for name, _ in events]

    assert "safety.rag_passed" not in names
    assert "safety.semantic_grounding_passed" not in names


def test_unexpected_verification_error_is_sanitized(
    monkeypatch,
):
    events = []

    def fail(*args):
        raise RuntimeError("Private provider credentials and document text.")

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        fail,
    )

    with pytest.raises(RAGSafetyError) as error:
        execute(events)

    assert (
        "safety.semantic_grounding_failed",
        {"reason": "verification_error"},
    ) in events

    assert "Private provider" not in str(error.value)
    assert "Private provider" not in json.dumps(events)


def test_expired_verification_cannot_release_answer(
    monkeypatch,
):
    events = []

    class ControlledDeadline:
        def __init__(self, seconds):
            self.expired = False

        def check(self):
            if self.expired:
                raise OperationTimeoutError()

        def remaining(self):
            return 0.0 if self.expired else 120.0

    deadline = ControlledDeadline(120.0)

    monkeypatch.setattr(
        "app.rag.safe_workflow.ExecutionDeadline",
        lambda seconds: deadline,
    )

    def late_success(*args):
        deadline.expired = True
        return True

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        late_success,
    )

    with pytest.raises(RAGSafetyError):
        execute(events)

    assert (
        "reliability.semantic_grounding_failed",
        {"error_code": "OPERATION_TIMEOUT"},
    ) in events

    assert (
        "safety.rag_blocked",
        {"stage": "semantic_timeout"},
    ) in events

    names = [name for name, _ in events]

    assert "safety.rag_passed" not in names
    assert "safety.semantic_grounding_passed" not in names


def test_mock_answer_records_safe_failure():
    events = []

    with pytest.raises(RAGSafetyError):
        execute(
            events,
            gateway=CountingGateway(mock=True),
        )

    assert (
        "safety.semantic_grounding_failed",
        {"reason": "mock_answer"},
    ) in events

    assert ANSWER not in json.dumps(events)

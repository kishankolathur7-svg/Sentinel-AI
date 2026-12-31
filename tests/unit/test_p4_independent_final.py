"""Independent P4 security boundary regression tests."""

import asyncio
from uuid import uuid4

import pytest

from app.core.interfaces import EvaluationResult, RetrievedChunk
from app.evaluation import protected_semantic_grounding as grounding
from app.evaluation.evidence_check import EvidenceQuote
from app.evaluation.semantic_grounding import (
    CalculationEvidence,
    ClaimEvidence,
)


class Verifier:
    async def verify(self, *args):
        return True


@pytest.fixture
def arguments():
    document_id = uuid4()

    return {
        "answer": "Revenue was 500.",
        "chunks": [
            RetrievedChunk(
                document_id=document_id,
                text="Revenue was 500.",
                score=0.9,
            )
        ],
        "claim_evidence": [
            ClaimEvidence(
                claim="Revenue was 500.",
                quotes=[
                    EvidenceQuote(
                        document_id=document_id,
                        quote="Revenue was 500.",
                    )
                ],
            )
        ],
        "authorized_document_ids": {document_id},
        "verifier": Verifier(),
        "completeness_verifier": Verifier(),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "timeout",
    [
        True,
        False,
        0,
        -1,
        float("inf"),
        float("nan"),
        "5",
        None,
        61,
    ],
)
async def test_invalid_timeout(arguments, timeout):
    result = await grounding.evaluate_protected_semantic_grounding(
        **arguments,
        timeout_seconds=timeout,
    )

    assert result.passed is False
    assert result.reasons == ["invalid_timeout"]


@pytest.mark.asyncio
async def test_answer_budget(arguments):
    arguments["answer"] = "A" * (grounding.MAX_ANSWER_CHARS + 1)

    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is False
    assert result.reasons == ["answer_budget_exceeded"]


@pytest.mark.asyncio
async def test_authorization_budget(arguments, monkeypatch):
    monkeypatch.setattr(
        grounding,
        "MAX_AUTHORIZED_DOCUMENTS",
        1,
    )

    arguments["authorized_document_ids"].add(uuid4())

    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is False
    assert result.reasons == ["authorization_budget_exceeded"]


@pytest.mark.asyncio
async def test_oversized_evidence_rejected_before_copy(
    arguments,
    monkeypatch,
):
    document_id = next(iter(arguments["authorized_document_ids"]))

    arguments["claim_evidence"] = [
        ClaimEvidence(
            claim="Revenue was 500.",
            quotes=[
                EvidenceQuote(
                    document_id=document_id,
                    quote="A" * (grounding.MAX_QUOTE_CHARS + 1),
                )
            ],
        )
    ]

    def forbidden_copy(value):
        pytest.fail("Oversized evidence reached deepcopy")

    monkeypatch.setattr(grounding, "deepcopy", forbidden_copy)

    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is False
    assert result.reasons == ["evidence_budget_exceeded"]


@pytest.mark.asyncio
async def test_unauthorized_quote_rejected_before_copy(
    arguments,
    monkeypatch,
):
    arguments["claim_evidence"] = [
        ClaimEvidence(
            claim="Revenue was 500.",
            quotes=[
                EvidenceQuote(
                    document_id=uuid4(),
                    quote="Revenue was 500.",
                )
            ],
        )
    ]

    def forbidden_copy(value):
        pytest.fail("Unauthorized evidence reached deepcopy")

    monkeypatch.setattr(grounding, "deepcopy", forbidden_copy)

    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is False
    assert result.reasons == ["unauthorized_evidence"]


@pytest.mark.asyncio
async def test_aggregate_evidence_budget(arguments, monkeypatch):
    monkeypatch.setattr(
        grounding,
        "MAX_EVIDENCE_CHARS",
        20,
    )

    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is False
    assert result.reasons == ["evidence_budget_exceeded"]


@pytest.mark.asyncio
async def test_excessive_operand_evidence(arguments):
    arguments["calculations"] = [
        CalculationEvidence(
            claim="Revenue was 500.",
            operation="total",
            operands=[500],
            operand_evidence=[[] for _ in range(101)],
            claimed_result=500,
        )
    ]

    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is False
    assert result.reasons == ["calculation_budget_exceeded"]


@pytest.mark.asyncio
async def test_outer_timeout(arguments, monkeypatch):
    async def slow_verification(**kwargs):
        await asyncio.sleep(1)
        return EvaluationResult(passed=True, reasons=[])

    monkeypatch.setattr(
        grounding,
        "evaluate_semantic_grounding",
        slow_verification,
    )

    result = await grounding.evaluate_protected_semantic_grounding(
        **arguments,
        timeout_seconds=0.01,
    )

    assert result.passed is False
    assert result.reasons == ["semantic_verification_timeout"]


@pytest.mark.asyncio
async def test_verifier_exception_is_safe(arguments, monkeypatch):
    async def broken_verification(**kwargs):
        raise RuntimeError("Internal provider information")

    monkeypatch.setattr(
        grounding,
        "evaluate_semantic_grounding",
        broken_verification,
    )

    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is False
    assert result.reasons == ["semantic_verification_failed"]


@pytest.mark.asyncio
async def test_valid_evidence_still_accepted(arguments):
    result = await grounding.evaluate_protected_semantic_grounding(**arguments)

    assert result.passed is True

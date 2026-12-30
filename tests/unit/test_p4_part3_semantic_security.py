import asyncio
from uuid import uuid4

import pytest

from app.core.interfaces import RetrievedChunk
from app.evaluation.evidence_check import EvidenceQuote
from app.evaluation.protected_semantic_grounding import (
    evaluate_protected_semantic_grounding,
)
from app.evaluation.semantic_grounding import (
    CalculationEvidence,
    ClaimEvidence,
)


class SupportingVerifier:
    async def verify(self, claim, evidence):
        return True


class RejectingVerifier:
    async def verify(self, claim, evidence):
        return False


class FailingVerifier:
    async def verify(self, claim, evidence):
        raise RuntimeError("Private provider failure")


class SlowVerifier:
    async def verify(self, claim, evidence):
        await asyncio.sleep(1)
        return True


class CompleteVerifier:
    async def verify(self, answer, verified_claims):
        return True


class IncompleteVerifier:
    async def verify(self, answer, verified_claims):
        return False


class NonBooleanVerifier:
    async def verify(self, claim, evidence):
        return 1


@pytest.fixture
def context():
    document_id = uuid4()

    text = "January revenue was 15000. February revenue was 22000."

    chunk = RetrievedChunk(
        document_id=document_id,
        text=text,
        score=0.9,
    )

    quote = EvidenceQuote(
        document_id=document_id,
        quote="January revenue was 15000.",
    )

    return {
        "answer": "Revenue in January was 15000.",
        "chunks": [chunk],
        "claim_evidence": [
            ClaimEvidence(
                claim="January revenue was 15000.",
                quotes=[quote],
            )
        ],
        "authorized_document_ids": {document_id},
        "verifier": SupportingVerifier(),
        "completeness_verifier": CompleteVerifier(),
    }


@pytest.mark.asyncio
async def test_authorized_paraphrase(context):
    result = await evaluate_protected_semantic_grounding(**context)
    assert result.passed


@pytest.mark.asyncio
async def test_unauthorized_document(context):
    context["authorized_document_ids"] = {uuid4()}

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed
    assert result.reasons == ["unauthorized_evidence"]


@pytest.mark.asyncio
async def test_empty_authorization(context):
    context["authorized_document_ids"] = set()

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_missing_claim_verifier(context):
    context["verifier"] = None

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_missing_completeness_verifier(context):
    context["completeness_verifier"] = None

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_unsupported_claim(context):
    context["verifier"] = RejectingVerifier()

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_incomplete_answer(context):
    context["completeness_verifier"] = IncompleteVerifier()

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_nonboolean_verifier_rejected(context):
    context["verifier"] = NonBooleanVerifier()

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_fabricated_quote(context):
    document_id = context["chunks"][0].document_id

    context["claim_evidence"] = [
        ClaimEvidence(
            claim="Revenue was 99999.",
            quotes=[
                EvidenceQuote(
                    document_id=document_id,
                    quote="Revenue was 99999.",
                )
            ],
        )
    ]

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_fabricated_document_reference(context):
    context["claim_evidence"] = [
        ClaimEvidence(
            claim="January revenue was 15000.",
            quotes=[
                EvidenceQuote(
                    document_id=uuid4(),
                    quote="January revenue was 15000.",
                )
            ],
        )
    ]

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_sensitive_answer_rejected(context):
    context["answer"] = "Contact user@example.com"

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed
    assert result.reasons == ["unsafe_answer"]


@pytest.mark.asyncio
async def test_provider_error_is_safe(context):
    context["verifier"] = FailingVerifier()

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed
    assert "Private provider failure" not in str(result)


@pytest.mark.asyncio
async def test_verifier_timeout(context):
    context["verifier"] = SlowVerifier()

    result = await evaluate_protected_semantic_grounding(
        **context,
        timeout_seconds=0.01,
    )

    assert not result.passed


@pytest.mark.asyncio
async def test_claim_budget(context):
    context["claim_evidence"] *= 101

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed
    assert result.reasons == ["claim_budget_exceeded"]


def calculation_context(context, claimed_result):
    document_id = context["chunks"][0].document_id

    january = EvidenceQuote(
        document_id=document_id,
        quote="January revenue was 15000.",
    )

    february = EvidenceQuote(
        document_id=document_id,
        quote="February revenue was 22000.",
    )

    claim = f"Total revenue was {claimed_result}."

    context["answer"] = claim

    context["claim_evidence"] = [
        ClaimEvidence(
            claim=claim,
            quotes=[january, february],
        )
    ]

    context["calculations"] = [
        CalculationEvidence(
            claim=claim,
            operation="total",
            operands=[15000, 22000],
            operand_evidence=[[january], [february]],
            claimed_result=claimed_result,
        )
    ]

    return context


@pytest.mark.asyncio
async def test_correct_calculation(context):
    context = calculation_context(context, 37000)

    result = await evaluate_protected_semantic_grounding(**context)

    assert result.passed


@pytest.mark.asyncio
async def test_wrong_calculation(context):
    context = calculation_context(context, 99999)

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.asyncio
async def test_unverified_operand(context):
    context = calculation_context(context, 37000)

    context["calculations"][0].operands[0] = 99999

    result = await evaluate_protected_semantic_grounding(**context)

    assert not result.passed


@pytest.mark.parametrize(
    "quote, expected",
    [
        ("Revenue was 15000.", "15000"),
        ("Revenue was 22000.", "22000"),
        ("Revenue was 15,000.", "15000"),
        ("Revenue was 15000.50.", "15000.50"),
        ("Loss was -15000.", "-15000"),
        ("Growth was 12.5%.", "12.5"),
    ],
)
def test_numeric_sentence_boundaries(quote, expected):
    from decimal import Decimal

    from app.evaluation.semantic_grounding import (
        _numeric_values_in_quote,
    )

    assert Decimal(expected) in _numeric_values_in_quote(quote)

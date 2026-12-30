import asyncio
from uuid import uuid4

import pytest

from app.core.interfaces import RetrievedChunk
from app.evaluation.evidence_check import EvidenceQuote
from app.evaluation.semantic_grounding import (
    CalculationEvidence,
    ClaimEvidence,
    DocumentEvidence,
    evaluate_semantic_grounding,
)


class FakeClaimVerifier:
    def __init__(self, supported: bool = True):
        self.supported = supported
        self.calls: list[tuple[str, list[DocumentEvidence]]] = []

    async def verify(
        self,
        claim: str,
        evidence: list[DocumentEvidence],
    ) -> bool:
        self.calls.append((claim, evidence))
        return self.supported


class FakeCompletenessVerifier:
    def __init__(self, complete: bool = True):
        self.complete = complete
        self.calls: list[tuple[str, list[str]]] = []

    async def verify(self, answer: str, verified_claims: list[str]) -> bool:
        self.calls.append((answer, verified_claims))
        return self.complete


def make_chunk(text: str, document_id=None) -> RetrievedChunk:
    return RetrievedChunk(
        document_id=document_id or uuid4(),
        text=text,
        score=0.9,
    )


def make_quote(text: str, document_id) -> EvidenceQuote:
    return EvidenceQuote(document_id=document_id, quote=text)


async def evaluate(
    answer: str,
    chunks: list[RetrievedChunk],
    mappings: list[ClaimEvidence],
    verifier=None,
    completeness=None,
    calculations=None,
    timeout_seconds: float = 1.0,
):
    return await evaluate_semantic_grounding(
        answer=answer,
        chunks=chunks,
        claim_evidence=mappings,
        verifier=verifier or FakeClaimVerifier(),
        completeness_verifier=completeness or FakeCompletenessVerifier(),
        calculations=calculations,
        timeout_seconds=timeout_seconds,
    )


@pytest.mark.asyncio
async def test_accepts_verified_paraphrased_claim():
    document_id = uuid4()
    quote = make_quote(
        "The employee must submit the report within 5 days.",
        document_id,
    )
    chunks = [make_chunk("The employee must submit the report within 5 days.", document_id)]
    mapping = ClaimEvidence(
        claim="Employees have five days to submit reports.",
        quotes=[quote],
    )

    result = await evaluate(
        "Employees have five days to submit reports.",
        chunks,
        [mapping],
    )

    assert result.passed


@pytest.mark.asyncio
async def test_rejects_fabricated_quotation():
    document_id = uuid4()
    chunks = [make_chunk("Employees submit reports within five days.", document_id)]
    mapping = ClaimEvidence(
        claim="Employees receive a monthly bonus.",
        quotes=[make_quote("Employees receive a monthly bonus.", document_id)],
    )

    result = await evaluate(
        "Employees receive a monthly bonus.",
        chunks,
        [mapping],
    )

    assert not result.passed
    assert result.reasons == ["unverified_evidence"]


@pytest.mark.asyncio
async def test_rejects_incorrect_document_id():
    actual_document = uuid4()
    incorrect_document = uuid4()
    chunks = [make_chunk("Revenue increased by 10 percent.", actual_document)]
    mapping = ClaimEvidence(
        claim="Revenue increased by 10 percent.",
        quotes=[make_quote("Revenue increased by 10 percent.", incorrect_document)],
    )

    result = await evaluate(
        "Revenue increased by 10 percent.",
        chunks,
        [mapping],
    )

    assert not result.passed
    assert result.reasons == ["unverified_evidence"]


@pytest.mark.asyncio
async def test_rejects_unsupported_claim():
    document_id = uuid4()
    quote = make_quote("Reports are due monthly.", document_id)
    chunks = [make_chunk("Reports are due monthly.", document_id)]
    mapping = ClaimEvidence(
        claim="Employees receive a monthly bonus.",
        quotes=[quote],
    )

    result = await evaluate(
        "Employees receive a monthly bonus.",
        chunks,
        [mapping],
        verifier=FakeClaimVerifier(False),
    )

    assert not result.passed
    assert result.reasons == ["unsupported_claim"]


@pytest.mark.asyncio
async def test_only_claim_specific_verified_quotes_reach_verifier():
    document_a = uuid4()
    document_b = uuid4()
    quote_a = make_quote("Employees receive 5 days of leave.", document_a)
    quote_b = make_quote("Reports must be submitted monthly.", document_b)

    chunks = [
        make_chunk(quote_a.quote, document_a),
        make_chunk(quote_b.quote, document_b),
    ]

    verifier = FakeClaimVerifier()
    completeness = FakeCompletenessVerifier()

    mappings = [
        ClaimEvidence("Employees receive five days of leave.", [quote_a]),
        ClaimEvidence("Reports are due monthly.", [quote_b]),
    ]

    result = await evaluate(
        "Employees receive five days of leave. Reports are due monthly.",
        chunks,
        mappings,
        verifier=verifier,
        completeness=completeness,
    )

    assert result.passed
    assert len(verifier.calls) == 2
    assert verifier.calls[0][1] == [DocumentEvidence(document_id=document_a, text=quote_a.quote)]
    assert verifier.calls[1][1] == [DocumentEvidence(document_id=document_b, text=quote_b.quote)]


@pytest.mark.asyncio
async def test_allows_multiple_quotes_from_multiple_documents():
    document_a = uuid4()
    document_b = uuid4()
    quote_a = make_quote("Product A sold 10 units.", document_a)
    quote_b = make_quote("Product B sold 20 units.", document_b)

    chunks = [
        make_chunk(quote_a.quote, document_a),
        make_chunk(quote_b.quote, document_b),
    ]

    verifier = FakeClaimVerifier()
    mapping = ClaimEvidence(
        claim="The two products sold 30 units in total.",
        quotes=[quote_a, quote_b],
    )

    result = await evaluate(
        "The two products sold 30 units in total.",
        chunks,
        [mapping],
        verifier=verifier,
    )

    assert result.passed
    assert len(verifier.calls[0][1]) == 2


@pytest.mark.asyncio
async def test_rejects_missing_claim_evidence():
    result = await evaluate(
        "Revenue increased.",
        [make_chunk("Revenue increased.")],
        [],
    )

    assert not result.passed
    assert result.reasons == ["missing_evidence"]


@pytest.mark.asyncio
async def test_rejects_malformed_claim_mapping():
    result = await evaluate(
        "Revenue increased.",
        [make_chunk("Revenue increased.")],
        [ClaimEvidence("Revenue increased.", [])],
    )

    assert not result.passed
    assert result.reasons == ["invalid_claim_evidence"]


@pytest.mark.asyncio
async def test_rejects_invalid_verifier_response():
    class InvalidVerifier:
        async def verify(self, claim, evidence):
            return "true"

    document_id = uuid4()
    quote = make_quote("Revenue increased.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    result = await evaluate(
        "Revenue increased.",
        chunks,
        [ClaimEvidence("Revenue increased.", [quote])],
        verifier=InvalidVerifier(),
    )

    assert not result.passed
    assert result.reasons == ["unsupported_claim"]


@pytest.mark.asyncio
async def test_rejects_incomplete_answer_coverage():
    document_id = uuid4()
    quote = make_quote("Revenue increased.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    result = await evaluate(
        "Revenue increased. The company also doubled its workforce.",
        chunks,
        [ClaimEvidence("Revenue increased.", [quote])],
        completeness=FakeCompletenessVerifier(False),
    )

    assert not result.passed
    assert result.reasons == ["incomplete_claim_coverage"]


@pytest.mark.asyncio
async def test_rejects_invalid_completeness_response():
    class InvalidCompletenessVerifier:
        async def verify(self, answer, verified_claims):
            return None

    document_id = uuid4()
    quote = make_quote("Revenue increased.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    result = await evaluate(
        "Revenue increased.",
        chunks,
        [ClaimEvidence("Revenue increased.", [quote])],
        completeness=InvalidCompletenessVerifier(),
    )

    assert not result.passed
    assert result.reasons == ["incomplete_claim_coverage"]


@pytest.mark.asyncio
async def test_rejects_verifier_exception_without_leaking_error():
    class BrokenVerifier:
        async def verify(self, claim, evidence):
            raise RuntimeError("secret provider credential")

    document_id = uuid4()
    quote = make_quote("Revenue increased.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    result = await evaluate(
        "Revenue increased.",
        chunks,
        [ClaimEvidence("Revenue increased.", [quote])],
        verifier=BrokenVerifier(),
    )

    assert not result.passed
    assert result.reasons == ["verification_failed"]
    assert "secret provider credential" not in str(result.reasons)


@pytest.mark.asyncio
async def test_shared_timeout_budget_fails_safely():
    class SlowVerifier:
        async def verify(self, claim, evidence):
            await asyncio.sleep(0.2)
            return True

    document_id = uuid4()
    quote = make_quote("Revenue increased.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    result = await evaluate(
        "Revenue increased.",
        chunks,
        [ClaimEvidence("Revenue increased.", [quote])],
        verifier=SlowVerifier(),
        timeout_seconds=0.02,
    )

    assert not result.passed
    assert result.reasons == ["verification_timeout"]


@pytest.mark.asyncio
async def test_calculation_accepts_verified_source_operands():
    document_a = uuid4()
    document_b = uuid4()

    quote_a = make_quote("Product A sold 10 units.", document_a)
    quote_b = make_quote("Product B sold 20 units.", document_b)

    chunks = [
        make_chunk(quote_a.quote, document_a),
        make_chunk(quote_b.quote, document_b),
    ]

    calculation = CalculationEvidence(
        claim="The total sales were 30 units.",
        operation="total",
        operands=[10, 20],
        operand_evidence=[[quote_a], [quote_b]],
        claimed_result=30,
    )

    mapping = ClaimEvidence(
        claim="The total sales were 30 units.",
        quotes=[quote_a, quote_b],
    )

    result = await evaluate(
        "The total sales were 30 units.",
        chunks,
        [mapping],
        calculations=[calculation],
    )

    assert result.passed


@pytest.mark.asyncio
async def test_rejects_fabricated_calculation_operand():
    document_id = uuid4()
    quote = make_quote("Product A sold 10 units.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    calculation = CalculationEvidence(
        claim="The total sales were 30 units.",
        operation="total",
        operands=[10, 20],
        operand_evidence=[[quote], [quote]],
        claimed_result=30,
    )

    mapping = ClaimEvidence(
        claim="The total sales were 30 units.",
        quotes=[quote],
    )

    result = await evaluate(
        "The total sales were 30 units.",
        chunks,
        [mapping],
        calculations=[calculation],
    )

    assert not result.passed
    assert result.reasons == ["invalid_calculation"]


@pytest.mark.asyncio
async def test_rejects_division_by_zero():
    document_id = uuid4()
    quote_a = make_quote("The numerator is 10.", document_id)
    quote_b = make_quote("The denominator is 0.", document_id)
    chunks = [make_chunk(quote_a.quote + " " + quote_b.quote, document_id)]

    calculation = CalculationEvidence(
        claim="The percentage is calculated.",
        operation="percentage",
        operands=[10, 0],
        operand_evidence=[[quote_a], [quote_b]],
        claimed_result=0,
    )

    mapping = ClaimEvidence(
        claim="The percentage is calculated.",
        quotes=[quote_a, quote_b],
    )

    result = await evaluate(
        "The percentage is calculated.",
        chunks,
        [mapping],
        calculations=[calculation],
    )

    assert not result.passed
    assert result.reasons == ["invalid_calculation"]


@pytest.mark.asyncio
async def test_rejects_non_finite_calculation_result():
    document_id = uuid4()
    quote = make_quote("The value is 10.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    calculation = CalculationEvidence(
        claim="The total is 10.",
        operation="total",
        operands=[10],
        operand_evidence=[[quote]],
        claimed_result=float("inf"),
    )

    mapping = ClaimEvidence(
        claim="The total is 10.",
        quotes=[quote],
    )

    result = await evaluate(
        "The total is 10.",
        chunks,
        [mapping],
        calculations=[calculation],
    )

    assert not result.passed
    assert result.reasons == ["invalid_calculation"]


@pytest.mark.asyncio
async def test_rejects_unsupported_calculation_operation():
    document_id = uuid4()
    quote = make_quote("The value is 10.", document_id)
    chunks = [make_chunk(quote.quote, document_id)]

    calculation = CalculationEvidence(
        claim="The result is 10.",
        operation="power",
        operands=[10],
        operand_evidence=[[quote]],
        claimed_result=10,
    )

    mapping = ClaimEvidence(
        claim="The result is 10.",
        quotes=[quote],
    )

    result = await evaluate(
        "The result is 10.",
        chunks,
        [mapping],
        calculations=[calculation],
    )

    assert not result.passed
    assert result.reasons == ["invalid_calculation"]

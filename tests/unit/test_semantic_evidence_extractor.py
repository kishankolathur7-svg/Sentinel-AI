"""Security tests for semantic evidence extraction."""

import json
from uuid import uuid4

import pytest

from app.core.interfaces import LLMResponse, RetrievedChunk
from app.evaluation.semantic_evidence_extractor import (
    EvidenceExtractionError,
    LLMSemanticEvidenceExtractor,
)


class FakeGateway:
    def __init__(self, payload, *, mock=False, fail=False):
        self.payload = payload
        self.mock = mock
        self.fail = fail
        self.calls = []

    def generate(self, prompt):
        self.calls.append(prompt)

        if self.fail:
            raise RuntimeError("Private provider error")

        return LLMResponse(
            text=self.payload,
            model="test-extractor",
            is_mock=self.mock,
        )


def sample():
    document_id = uuid4()

    chunks = [
        RetrievedChunk(
            document_id=document_id,
            text=("January revenue was 15000 INR. February revenue was 22000 INR."),
            score=0.99,
        )
    ]

    january = {
        "document_id": str(document_id),
        "quote": "January revenue was 15000 INR.",
    }

    february = {
        "document_id": str(document_id),
        "quote": "February revenue was 22000 INR.",
    }

    payload = {
        "claims": [
            {
                "claim": "January revenue was 15000 INR.",
                "quotes": [january],
            }
        ],
        "calculations": [
            {
                "claim": "Total revenue was 37000 INR.",
                "operation": "total",
                "operands": [15000, 22000],
                "operand_evidence": [
                    [january],
                    [february],
                ],
                "claimed_result": 37000,
            }
        ],
    }

    return document_id, chunks, payload


@pytest.mark.asyncio
async def test_extracts_claims_and_calculations():
    document_id, chunks, payload = sample()

    gateway = FakeGateway(json.dumps(payload))
    extractor = LLMSemanticEvidenceExtractor(gateway)

    result = await extractor.extract(
        "January revenue was 15000 INR. Total was 37000 INR.",
        chunks,
        authorized_document_ids={document_id},
    )

    assert len(result.claims) == 1
    assert len(result.calculations) == 1
    assert result.claims[0].quotes[0].document_id == document_id
    assert result.calculations[0].operands == [15000, 22000]
    assert result.calculations[0].claimed_result == 37000
    assert len(gateway.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        "",
        "not JSON",
        "[]",
        "{}",
        '{"claims":[],"calculations":[]}',
        '{"claims":true,"calculations":[]}',
        '{"claims":[],"claims":[],"calculations":[]}',
        '{"claims":[],"calculations":[],"passed":true}',
        "NaN",
        "Infinity",
        "x" * 250001,
    ],
)
async def test_malformed_responses_rejected(response):
    document_id, chunks, _ = sample()

    extractor = LLMSemanticEvidenceExtractor(FakeGateway(response))

    with pytest.raises(EvidenceExtractionError):
        await extractor.extract(
            "Revenue question.",
            chunks,
            authorized_document_ids={document_id},
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mutation",
    [
        "unauthorized_quote",
        "fabricated_quote",
        "empty_quotes",
        "invalid_uuid",
        "extra_claim_key",
        "unsupported_operation",
        "boolean_operand",
        "string_operand",
        "missing_operand_evidence",
        "fabricated_operand_quote",
        "nonfinite_result",
        "oversized_claim",
        "empty_operands",
    ],
)
async def test_invalid_evidence_rejected(mutation):
    document_id, chunks, payload = sample()

    claim = payload["claims"][0]
    calculation = payload["calculations"][0]

    if mutation == "unauthorized_quote":
        claim["quotes"][0]["document_id"] = str(uuid4())
    elif mutation == "fabricated_quote":
        claim["quotes"][0]["quote"] = "Revenue was 99999 INR."
    elif mutation == "empty_quotes":
        claim["quotes"] = []
    elif mutation == "invalid_uuid":
        claim["quotes"][0]["document_id"] = "invalid"
    elif mutation == "extra_claim_key":
        claim["passed"] = True
    elif mutation == "unsupported_operation":
        calculation["operation"] = "multiply"
    elif mutation == "boolean_operand":
        calculation["operands"][0] = True
    elif mutation == "string_operand":
        calculation["operands"][0] = "15000"
    elif mutation == "missing_operand_evidence":
        calculation["operand_evidence"] = []
    elif mutation == "fabricated_operand_quote":
        calculation["operand_evidence"][1][0]["quote"] = "Fake quote."
    elif mutation == "nonfinite_result":
        calculation["claimed_result"] = float("inf")
    elif mutation == "oversized_claim":
        claim["claim"] = "x" * 12001
    elif mutation == "empty_operands":
        calculation["operands"] = []

    extractor = LLMSemanticEvidenceExtractor(FakeGateway(json.dumps(payload)))

    with pytest.raises(EvidenceExtractionError):
        await extractor.extract(
            "Revenue question.",
            chunks,
            authorized_document_ids={document_id},
        )


@pytest.mark.asyncio
async def test_unauthorized_context_never_reaches_provider():
    _, chunks, payload = sample()

    gateway = FakeGateway(json.dumps(payload))
    extractor = LLMSemanticEvidenceExtractor(gateway)

    with pytest.raises(EvidenceExtractionError):
        await extractor.extract(
            "Revenue question.",
            chunks,
            authorized_document_ids={uuid4()},
        )

    assert gateway.calls == []


@pytest.mark.asyncio
async def test_empty_context_never_reaches_provider():
    document_id, _, payload = sample()

    gateway = FakeGateway(json.dumps(payload))
    extractor = LLMSemanticEvidenceExtractor(gateway)

    with pytest.raises(EvidenceExtractionError):
        await extractor.extract(
            "Revenue question.",
            [],
            authorized_document_ids={document_id},
        )

    assert gateway.calls == []


@pytest.mark.asyncio
async def test_mock_provider_rejected():
    document_id, chunks, payload = sample()

    extractor = LLMSemanticEvidenceExtractor(FakeGateway(json.dumps(payload), mock=True))

    with pytest.raises(EvidenceExtractionError):
        await extractor.extract(
            "Revenue question.",
            chunks,
            authorized_document_ids={document_id},
        )


@pytest.mark.asyncio
async def test_provider_exception_is_sanitized():
    document_id, chunks, payload = sample()

    extractor = LLMSemanticEvidenceExtractor(FakeGateway(json.dumps(payload), fail=True))

    with pytest.raises(EvidenceExtractionError) as error:
        await extractor.extract(
            "Revenue question.",
            chunks,
            authorized_document_ids={document_id},
        )

    assert "Private provider error" not in str(error.value)


@pytest.mark.asyncio
async def test_extraction_is_not_arithmetic_verification():
    document_id, chunks, payload = sample()

    payload["calculations"][0]["claimed_result"] = 99999

    extractor = LLMSemanticEvidenceExtractor(FakeGateway(json.dumps(payload)))

    result = await extractor.extract(
        "Total revenue was 99999 INR.",
        chunks,
        authorized_document_ids={document_id},
    )

    # Extraction produces candidate evidence only.
    # The existing semantic evaluator must reject bad arithmetic.
    assert result.calculations[0].claimed_result == 99999


@pytest.mark.parametrize(
    "timeout",
    [0, -1, 61, True, float("nan"), float("inf")],
)
def test_invalid_timeout_rejected(timeout):
    with pytest.raises(EvidenceExtractionError):
        LLMSemanticEvidenceExtractor(
            FakeGateway("{}"),
            timeout_seconds=timeout,
        )

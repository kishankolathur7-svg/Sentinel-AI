"""Verify cited quotations, not semantic entailment or answer correctness."""

from dataclasses import dataclass
from uuid import UUID

from app.core.interfaces import EvaluationResult, RetrievedChunk
from app.evaluation.grounding_evaluator import normalize


@dataclass(frozen=True)
class EvidenceQuote:
    document_id: UUID
    quote: str


def verify_evidence(quotes: list[EvidenceQuote], chunks: list[RetrievedChunk]) -> EvaluationResult:
    if not isinstance(quotes, list) or not quotes:
        return EvaluationResult(passed=False, reasons=["missing_evidence"])

    if not isinstance(chunks, list) or not chunks:
        return EvaluationResult(passed=False, reasons=["missing_context"])

    if any(
        not isinstance(chunk, RetrievedChunk)
        or not isinstance(chunk.text, str)
        or not chunk.text.strip()
        for chunk in chunks
    ):
        return EvaluationResult(passed=False, reasons=["invalid_context"])

    for evidence in quotes:
        if (
            not isinstance(evidence, EvidenceQuote)
            or not isinstance(evidence.document_id, UUID)
            or not isinstance(evidence.quote, str)
        ):
            return EvaluationResult(passed=False, reasons=["invalid_evidence"])

        quote = normalize(evidence.quote)
        if not quote or not any(
            chunk.document_id == evidence.document_id and quote in normalize(chunk.text)
            for chunk in chunks
        ):
            return EvaluationResult(passed=False, reasons=["unverified_evidence"])
    return EvaluationResult(passed=True, reasons=[])

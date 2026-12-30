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
    if not quotes:
        return EvaluationResult(passed=False, reasons=["missing_evidence"])
    for evidence in quotes:
        quote = normalize(evidence.quote)
        if not quote or not any(
            chunk.document_id == evidence.document_id and quote in normalize(chunk.text)
            for chunk in chunks
        ):
            return EvaluationResult(passed=False, reasons=["unverified_evidence"])
    return EvaluationResult(passed=True, reasons=[])

"""Conservative extractive evidence check, not semantic fact verification."""

import unicodedata

from app.core.interfaces import EvaluationResult, RetrievedChunk


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def evaluate_grounding(answer: str, chunks: list[RetrievedChunk]) -> EvaluationResult:
    # Require a contiguous verbatim excerpt. Do not accept token overlap as proof.
    excerpt = normalize(answer)
    if excerpt and any(excerpt in normalize(chunk.text) for chunk in chunks):
        return EvaluationResult(passed=True, reasons=[])
    return EvaluationResult(passed=False, reasons=["no_verbatim_evidence"])

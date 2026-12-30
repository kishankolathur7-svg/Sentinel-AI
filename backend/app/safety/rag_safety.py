"""Public RAG safety interface for P2 integration."""

from app.core.interfaces import EvaluationResult, RetrievedChunk
from app.evaluation.grounding_evaluator import evaluate_grounding
from app.safety.advanced_context import validate_advanced_context
from app.safety.document_privacy import (
    PrivacyResult,
    validate_document_privacy,
)
from app.safety.safety_pipeline import safety_pipeline
from app.safety.schemas import SafetyResult


def validate_question(query: object) -> SafetyResult:
    """Validate a question before embedding or generation."""
    return safety_pipeline.check_input(query)


def validate_context(chunks: list[RetrievedChunk]) -> SafetyResult:
    """Validate retrieved context before LLM generation."""
    return validate_advanced_context(chunks)


def validate_answer(answer: object) -> SafetyResult:
    """Validate generated answer text before publication."""
    return safety_pipeline.check_output(answer)


def validate_answer_grounding(
    answer: str,
    chunks: list[RetrievedChunk],
) -> EvaluationResult:
    """Check verbatim evidence separately from output safety."""
    safety_result = validate_answer(answer)

    if not safety_result.allowed:
        return EvaluationResult(
            passed=False,
            reasons=safety_result.violations,
        )

    context_result = validate_context(chunks)

    if not context_result.allowed:
        return EvaluationResult(
            passed=False,
            reasons=context_result.violations,
        )

    return evaluate_grounding(answer, chunks)


def prepare_document_for_embedding(text: object) -> PrivacyResult:
    """Return approved or redacted text before embedding."""
    return validate_document_privacy(text)

"""Authorization-aware semantic grounding boundary."""

from collections.abc import Collection
from copy import deepcopy
from uuid import UUID

from app.core.interfaces import EvaluationResult, RetrievedChunk
from app.evaluation.semantic_grounding import (
    CalculationEvidence,
    ClaimCompletenessVerifier,
    ClaimEvidence,
    ClaimVerifier,
    evaluate_semantic_grounding,
)
from app.safety.advanced_context import validate_advanced_context
from app.safety.safety_pipeline import safety_pipeline


def _failure(reason: str) -> EvaluationResult:
    return EvaluationResult(
        passed=False,
        reasons=[reason],
    )


async def evaluate_protected_semantic_grounding(
    answer: str,
    chunks: list[RetrievedChunk],
    claim_evidence: list[ClaimEvidence],
    *,
    authorized_document_ids: Collection[UUID],
    verifier: ClaimVerifier | None,
    completeness_verifier: ClaimCompletenessVerifier | None,
    calculations: list[CalculationEvidence] | None = None,
    timeout_seconds: float = 5.0,
) -> EvaluationResult:
    """Verify authorized evidence before accepting a semantic answer."""

    try:
        authorized = frozenset(authorized_document_ids)

        if not authorized or any(not isinstance(value, UUID) for value in authorized):
            return _failure("invalid_authorization")

        if not isinstance(chunks, list) or not chunks:
            return _failure("invalid_context")

        if any(not isinstance(chunk, RetrievedChunk) for chunk in chunks):
            return _failure("invalid_context")

        if any(chunk.document_id not in authorized for chunk in chunks):
            return _failure("unauthorized_evidence")

        if not safety_pipeline.check_output(answer).allowed:
            return _failure("unsafe_answer")

        if not validate_advanced_context(chunks).allowed:
            return _failure("unsafe_context")

        if verifier is None or completeness_verifier is None:
            return _failure("verifier_unavailable")

        if not isinstance(claim_evidence, list):
            return _failure("invalid_claim_evidence")

        if len(claim_evidence) > 100:
            return _failure("claim_budget_exceeded")

        if calculations is not None:
            if not isinstance(calculations, list):
                return _failure("invalid_calculation")

            if len(calculations) > 100:
                return _failure("calculation_budget_exceeded")

        # Isolate caller-owned mutable evidence before verification.
        safe_chunks = deepcopy(chunks)
        safe_claims = deepcopy(claim_evidence)
        safe_calculations = deepcopy(calculations)

        for item in safe_claims:
            if not isinstance(item, ClaimEvidence):
                return _failure("invalid_claim_evidence")

            if not isinstance(item.quotes, list):
                return _failure("invalid_claim_evidence")

            if len(item.quotes) > 20:
                return _failure("evidence_budget_exceeded")

            if not safety_pipeline.check_output(item.claim).allowed:
                return _failure("unsafe_claim")

        if safe_calculations:
            for item in safe_calculations:
                if not isinstance(item, CalculationEvidence):
                    return _failure("invalid_calculation")

                if not isinstance(item.operands, list):
                    return _failure("invalid_calculation")

                if len(item.operands) > 100:
                    return _failure("calculation_budget_exceeded")

                if not isinstance(item.operand_evidence, list):
                    return _failure("invalid_calculation")

                for quotes in item.operand_evidence:
                    if not isinstance(quotes, list):
                        return _failure("invalid_calculation")

                    if len(quotes) > 20:
                        return _failure("evidence_budget_exceeded")

        result = await evaluate_semantic_grounding(
            answer=answer,
            chunks=safe_chunks,
            claim_evidence=safe_claims,
            verifier=verifier,
            completeness_verifier=completeness_verifier,
            calculations=safe_calculations,
            timeout_seconds=timeout_seconds,
        )

        if not isinstance(result, EvaluationResult):
            return _failure("invalid_verification_result")

        if result.passed is not True:
            return _failure("semantic_grounding_failed")

        return EvaluationResult(
            passed=True,
            reasons=[],
        )

    except Exception:
        return _failure("semantic_verification_failed")

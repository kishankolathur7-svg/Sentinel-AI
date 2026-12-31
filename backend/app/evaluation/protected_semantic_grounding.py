"""Authorization-aware semantic grounding boundary."""

import asyncio
import math
from collections.abc import Collection
from copy import deepcopy
from uuid import UUID

from app.core.interfaces import EvaluationResult, RetrievedChunk
from app.evaluation.evidence_check import EvidenceQuote
from app.evaluation.semantic_grounding import (
    CalculationEvidence,
    ClaimCompletenessVerifier,
    ClaimEvidence,
    ClaimVerifier,
    evaluate_semantic_grounding,
)
from app.safety.advanced_context import validate_advanced_context
from app.safety.safety_pipeline import safety_pipeline

MAX_AUTHORIZED_DOCUMENTS = 10000
MAX_ANSWER_CHARS = 40000
MAX_CLAIM_CHARS = 12000
MAX_QUOTE_CHARS = 12000
MAX_EVIDENCE_CHARS = 200000
MAX_TIMEOUT_SECONDS = 60.0


def _valid_timeout(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 < value <= MAX_TIMEOUT_SECONDS


def _bounded_evidence(
    claims: list[ClaimEvidence],
    calculations: list[CalculationEvidence] | None,
    authorized: frozenset[UUID],
) -> str | None:
    """Reject malformed or excessive evidence before copying it."""

    total_chars = 0

    def check_text(value: object, limit: int) -> str | None:
        nonlocal total_chars

        if type(value) is not str or not value:
            return "invalid_evidence_text"

        if len(value) > limit:
            return "evidence_budget_exceeded"

        total_chars += len(value)

        if total_chars > MAX_EVIDENCE_CHARS:
            return "evidence_budget_exceeded"

        return None

    def check_quotes(quotes: object) -> str | None:
        if type(quotes) is not list:
            return "invalid_claim_evidence"

        if len(quotes) > 20:
            return "evidence_budget_exceeded"

        for quote in quotes:
            if type(quote) is not EvidenceQuote:
                return "invalid_claim_evidence"

            if not isinstance(quote.document_id, UUID) or quote.document_id not in authorized:
                return "unauthorized_evidence"

            error = check_text(quote.quote, MAX_QUOTE_CHARS)

            if error is not None:
                return error

        return None

    for item in claims:
        if type(item) is not ClaimEvidence:
            return "invalid_claim_evidence"

        error = check_text(item.claim, MAX_CLAIM_CHARS)

        if error is not None:
            return error

        error = check_quotes(item.quotes)

        if error is not None:
            return error

    for item in calculations or []:
        if type(item) is not CalculationEvidence:
            return "invalid_calculation"

        error = check_text(item.claim, MAX_CLAIM_CHARS)

        if error is not None:
            return error

        if type(item.operation) is not str or item.operation not in {
            "total",
            "average",
            "percentage",
            "comparison",
        }:
            return "invalid_calculation"

        if type(item.operands) is not list:
            return "invalid_calculation"

        if len(item.operands) > 100:
            return "calculation_budget_exceeded"

        if type(item.operand_evidence) is not list:
            return "invalid_calculation"

        if len(item.operand_evidence) > 100:
            return "calculation_budget_exceeded"

        if len(item.operands) != len(item.operand_evidence):
            return "invalid_calculation"

        for value in [*item.operands, item.claimed_result]:
            if type(value) not in (int, float):
                return "invalid_calculation"

            if not math.isfinite(value):
                return "invalid_calculation"

        for quotes in item.operand_evidence:
            error = check_quotes(quotes)

            if error is not None:
                return error

    return None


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
        if not _valid_timeout(timeout_seconds):
            return _failure("invalid_timeout")

        if type(answer) is not str or not answer:
            return _failure("invalid_answer")

        if len(answer) > MAX_ANSWER_CHARS:
            return _failure("answer_budget_exceeded")

        if (
            not isinstance(authorized_document_ids, Collection)
            or len(authorized_document_ids) > MAX_AUTHORIZED_DOCUMENTS
        ):
            return _failure("authorization_budget_exceeded")

        authorized = frozenset(authorized_document_ids)

        if not authorized or any(not isinstance(value, UUID) for value in authorized):
            return _failure("invalid_authorization")

        if not isinstance(chunks, list) or not chunks:
            return _failure("invalid_context")

        if len(chunks) > 10:
            return _failure("unsafe_context")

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

        error = _bounded_evidence(
            claim_evidence,
            calculations,
            authorized,
        )

        if error is not None:
            return _failure(error)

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

        deadline = asyncio.timeout(float(timeout_seconds))

        try:
            async with deadline:
                result = await evaluate_semantic_grounding(
                    answer=answer,
                    chunks=safe_chunks,
                    claim_evidence=safe_claims,
                    verifier=verifier,
                    completeness_verifier=completeness_verifier,
                    calculations=safe_calculations,
                    timeout_seconds=timeout_seconds,
                )
        except TimeoutError:
            return _failure("semantic_verification_timeout")

        if deadline.expired():
            return _failure("semantic_verification_timeout")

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

"""Fail-closed semantic grounding with document-level evidence verification."""

import asyncio
import math
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol
from uuid import UUID

from app.core.interfaces import EvaluationResult, RetrievedChunk
from app.evaluation.evidence_check import EvidenceQuote, verify_evidence
from app.evaluation.grounding_evaluator import normalize


@dataclass(frozen=True)
class DocumentEvidence:
    """A verified quotation associated with its source document."""

    document_id: UUID
    text: str


@dataclass(frozen=True)
class ClaimEvidence:
    """Supporting quotations for one material factual claim."""

    claim: str
    quotes: list[EvidenceQuote]


@dataclass(frozen=True)
class CalculationEvidence:
    """A calculation whose operands each have supporting document quotations."""

    claim: str
    operation: str
    operands: list[float]
    operand_evidence: list[list[EvidenceQuote]]
    claimed_result: float


class ClaimVerifier(Protocol):
    """Checks whether verified evidence supports an individual claim."""

    async def verify(
        self,
        claim: str,
        evidence: list[DocumentEvidence],
    ) -> bool: ...


class ClaimCompletenessVerifier(Protocol):
    """Independently checks the complete answer against verified claims."""

    async def verify(
        self,
        answer: str,
        verified_claims: list[str],
    ) -> bool: ...


_NUMERIC_PATTERN = re.compile(r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?(?!\w|\.\d)")

_ALLOWED_OPERATIONS = {"total", "average", "percentage", "comparison"}
_RESULT_TOLERANCE = Decimal("0.000001")


def _failure(reason: str) -> EvaluationResult:
    """Return a safe reason code without including sensitive input."""

    return EvaluationResult(passed=False, reasons=[reason])


def _valid_quote(quote: object) -> bool:
    return (
        isinstance(quote, EvidenceQuote)
        and isinstance(quote.document_id, UUID)
        and isinstance(quote.quote, str)
        and bool(quote.quote.strip())
    )


def _valid_chunks(chunks: object) -> bool:
    return (
        isinstance(chunks, list)
        and bool(chunks)
        and all(
            isinstance(chunk, RetrievedChunk)
            and isinstance(chunk.document_id, UUID)
            and isinstance(chunk.text, str)
            and bool(chunk.text.strip())
            for chunk in chunks
        )
    )


def _valid_claim_evidence(item: object) -> bool:
    return (
        isinstance(item, ClaimEvidence)
        and isinstance(item.claim, str)
        and bool(item.claim.strip())
        and isinstance(item.quotes, list)
        and bool(item.quotes)
        and all(_valid_quote(quote) for quote in item.quotes)
    )


def _decimal_value(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None

    if isinstance(value, float) and not math.isfinite(value):
        return None

    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None

    return result if result.is_finite() else None


def _numeric_values_in_quote(quote: str) -> set[Decimal]:
    """Extract numeric literals from a quotation for operand traceability."""

    values: set[Decimal] = set()

    for match in _NUMERIC_PATTERN.finditer(quote):
        raw = match.group(0).replace(",", "").removesuffix("%")
        try:
            value = Decimal(raw)
        except InvalidOperation:
            continue

        if value.is_finite():
            values.add(value)

    return values


def _calculate(operation: str, operands: list[Decimal]) -> Decimal | None:
    """Perform only explicitly supported deterministic calculations."""

    if operation not in _ALLOWED_OPERATIONS or not operands:
        return None

    if operation == "total":
        return sum(operands, Decimal(0))

    if operation == "average":
        return sum(operands, Decimal(0)) / Decimal(len(operands))

    if operation == "percentage":
        if len(operands) != 2 or operands[1] == 0:
            return None
        return operands[0] / operands[1] * Decimal(100)

    if operation == "comparison":
        if len(operands) != 2:
            return None
        return operands[0] - operands[1]

    return None


def _validate_calculation(
    calculation: CalculationEvidence,
    chunks: list[RetrievedChunk],
) -> bool:
    """Verify operand provenance and arithmetic without trusting an LLM."""

    if (
        not isinstance(calculation.claim, str)
        or not calculation.claim.strip()
        or not isinstance(calculation.operation, str)
        or calculation.operation not in _ALLOWED_OPERATIONS
        or not isinstance(calculation.operands, list)
        or not isinstance(calculation.operand_evidence, list)
        or len(calculation.operands) != len(calculation.operand_evidence)
        or not calculation.operands
    ):
        return False

    operands: list[Decimal] = []

    for operand, quotes in zip(
        calculation.operands,
        calculation.operand_evidence,
        strict=True,
    ):
        numeric_operand = _decimal_value(operand)

        if (
            numeric_operand is None
            or not isinstance(quotes, list)
            or not quotes
            or any(not _valid_quote(quote) for quote in quotes)
        ):
            return False

        evidence_result = verify_evidence(quotes, chunks)
        if evidence_result.passed is not True:
            return False

        # Every operand must appear numerically in at least one of its
        # verified source quotations. Arithmetic alone is not provenance.
        if not any(numeric_operand in _numeric_values_in_quote(quote.quote) for quote in quotes):
            return False

        operands.append(numeric_operand)

    expected = _calculate(calculation.operation, operands)
    claimed = _decimal_value(calculation.claimed_result)

    if expected is None or claimed is None:
        return False

    return abs(expected - claimed) <= _RESULT_TOLERANCE


async def evaluate_semantic_grounding(
    answer: str,
    chunks: list[RetrievedChunk],
    claim_evidence: list[ClaimEvidence],
    verifier: ClaimVerifier | None,
    completeness_verifier: ClaimCompletenessVerifier | None,
    calculations: list[CalculationEvidence] | None = None,
    timeout_seconds: float = 5.0,
) -> EvaluationResult:
    """Evaluate claims, source quotations, calculations and answer completeness.

    All asynchronous verifier calls share one total timeout budget.
    The supplied chunks must already be authorized by the calling workflow.
    """

    if not isinstance(answer, str) or not answer.strip():
        return _failure("missing_answer")

    if not _valid_chunks(chunks):
        return _failure("invalid_context")

    if not isinstance(claim_evidence, list) or not claim_evidence:
        return _failure("missing_evidence")

    if any(not _valid_claim_evidence(item) for item in claim_evidence):
        return _failure("invalid_claim_evidence")

    if verifier is None or completeness_verifier is None:
        return _failure("verifier_unavailable")

    if (
        isinstance(timeout_seconds, bool)
        or not isinstance(timeout_seconds, (int, float))
        or not math.isfinite(timeout_seconds)
        or timeout_seconds <= 0
    ):
        return _failure("invalid_timeout")

    if calculations is None:
        calculations = []

    if not isinstance(calculations, list) or any(
        not isinstance(item, CalculationEvidence) for item in calculations
    ):
        return _failure("invalid_calculation")

    normalized_claims = [normalize(item.claim) for item in claim_evidence]

    if any(not claim for claim in normalized_claims):
        return _failure("invalid_claim")

    if len(set(normalized_claims)) != len(normalized_claims):
        return _failure("duplicate_claim")

    calculation_claims: set[str] = set()
    for calculation in calculations:
        if not isinstance(calculation.claim, str) or not calculation.claim.strip():
            return _failure("invalid_calculation")
        calculation_claims.add(normalize(calculation.claim))

    if not calculation_claims.issubset(set(normalized_claims)):
        return _failure("calculation_claim_missing_evidence")

    try:
        # This is one total deadline for all asynchronous verification stages.
        async with asyncio.timeout(float(timeout_seconds)):
            verified_claims: list[str] = []

            for item in claim_evidence:
                evidence_result = verify_evidence(item.quotes, chunks)

                if evidence_result.passed is not True:
                    return _failure("unverified_evidence")

                # Pass only the exact verified quotations for this claim.
                verified_evidence = [
                    DocumentEvidence(
                        document_id=quote.document_id,
                        text=normalize(quote.quote),
                    )
                    for quote in item.quotes
                ]

                supported = await verifier.verify(item.claim, verified_evidence)

                if supported is not True:
                    return _failure("unsupported_claim")

                verified_claims.append(item.claim)

            for calculation in calculations:
                if not _validate_calculation(calculation, chunks):
                    return _failure("invalid_calculation")

            complete = await completeness_verifier.verify(
                answer,
                verified_claims,
            )

            if complete is not True:
                return _failure("incomplete_claim_coverage")

    except TimeoutError:
        return _failure("verification_timeout")
    except Exception:
        # Do not expose provider exceptions, document text or credentials.
        return _failure("verification_failed")

    return EvaluationResult(passed=True, reasons=[])

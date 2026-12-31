"""Opt-in safe RAG entrypoint. Call only with server-authorized document IDs."""

import asyncio
from collections.abc import Callable, Collection
from uuid import UUID

from app.core.interfaces import Embedder, LLMGateway, RetrievedChunk
from app.evaluation.grounding_evaluator import evaluate_grounding
from app.evaluation.llm_semantic_verifiers import (
    LLMClaimCompletenessVerifier,
    LLMClaimVerifier,
)
from app.evaluation.protected_semantic_grounding import (
    evaluate_protected_semantic_grounding,
)
from app.evaluation.semantic_evidence_extractor import (
    LLMSemanticEvidenceExtractor,
)
from app.rag.answering import answer_with_context
from app.rag.pipeline import retrieve_relevant_chunks
from app.rag.results import RAGResult, RAGSource
from app.reliability.bounded_embedding import (
    BoundedEmbedder,
    ExecutionDeadline,
)
from app.reliability.exceptions import (
    OperationTimeoutError,
    SentinelError,
)
from app.reliability.reliable_llm import ReliableLLMGateway
from app.reliability.retry import RetryConfig
from app.safety.advanced_context import validate_advanced_context
from app.safety.safety_pipeline import safety_pipeline


class RAGSafetyError(SentinelError):
    error_code = "RAG_SAFETY_BLOCKED"
    default_message = "The request could not be answered safely."


def _semantic_gateway(gateway: LLMGateway) -> LLMGateway:
    """Disable reliability-layer retries and fallback for verification."""

    primary = gateway
    seen: set[int] = set()

    while isinstance(primary, ReliableLLMGateway):
        identity = id(primary)

        if identity in seen or len(seen) >= 16:
            raise ValueError("Invalid verification gateway configuration.")

        seen.add(identity)
        primary = primary.primary

    return ReliableLLMGateway(
        primary,
        enable_retry=False,
        enable_fallback=False,
    )


async def _verify_semantic_answer(
    answer: str,
    chunks: list[RetrievedChunk],
    gateway: LLMGateway,
    authorized_document_ids: Collection[UUID],
) -> bool:
    """Extract and verify evidence inside the protected boundary."""

    authorized = frozenset(authorized_document_ids)

    if not authorized or len(authorized) > 10_000:
        return False

    if any(not isinstance(item, UUID) for item in authorized):
        return False

    if not chunks or len(chunks) > 10:
        return False

    if any(chunk.document_id not in authorized for chunk in chunks):
        return False

    if not safety_pipeline.check_output(answer).allowed:
        return False

    if not validate_advanced_context(chunks).allowed:
        return False

    gateway = _semantic_gateway(gateway)

    extractor = LLMSemanticEvidenceExtractor(
        gateway,
        timeout_seconds=15.0,
    )

    evidence = await extractor.extract(
        answer,
        chunks,
        authorized_document_ids=set(authorized),
    )

    result = await evaluate_protected_semantic_grounding(
        answer=answer,
        chunks=chunks,
        claim_evidence=evidence.claims,
        authorized_document_ids=authorized,
        verifier=LLMClaimVerifier(gateway),
        completeness_verifier=LLMClaimCompletenessVerifier(gateway),
        calculations=evidence.calculations,
        timeout_seconds=30.0,
    )

    return result.passed is True


def _run_semantic_verification(
    answer: str,
    chunks: list[RetrievedChunk],
    gateway: LLMGateway,
    authorized_document_ids: Collection[UUID],
) -> bool:
    """Bridge synchronous RAG and asynchronous semantic verification."""

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        # This synchronous entrypoint must not block an active event loop.
        return False

    try:
        return (
            asyncio.run(
                _verify_semantic_answer(
                    answer,
                    chunks,
                    gateway,
                    authorized_document_ids,
                )
            )
            is True
        )
    except Exception:
        return False


def run_safe_rag_workflow(
    query: str,
    embedder: Embedder,
    llm: LLMGateway,
    candidates: list[tuple[RetrievedChunk, list[float]]],
    *,
    authorized_document_ids: Collection[UUID],
    audit: Callable[[str, dict], None],
    limit: int = 5,
    require_semantic_grounding: bool = False,
) -> RAGResult:
    # Audit callback must persist metadata using trusted actor/task/trace context.
    deadline = ExecutionDeadline(120.0)

    def block(stage: str):
        audit("safety.rag_blocked", {"stage": stage})
        raise RAGSafetyError()

    if type(require_semantic_grounding) is not bool:
        block("semantic_configuration")

    if not safety_pipeline.check_input(query).allowed:
        block("input")
    if any(chunk.document_id not in authorized_document_ids for chunk, _ in candidates):
        block("authorization")
    try:
        chunks = retrieve_relevant_chunks(
            query,
            BoundedEmbedder(
                embedder,
                enable_retry=True,
                config=RetryConfig(max_attempts=3),
                deadline=deadline,
            ),
            candidates,
            limit,
        )
        if not validate_advanced_context(chunks).allowed:
            block("context")
        gateway = llm if isinstance(llm, ReliableLLMGateway) else ReliableLLMGateway(llm)
        deadline.check()
        answer = answer_with_context(query, chunks, gateway)
        deadline.check()
    except RAGSafetyError:
        raise
    except SentinelError as error:
        audit("reliability.rag_failed", {"error_code": error.error_code})
        raise
    if not safety_pipeline.check_output(answer.text).allowed:
        block("output")
    if not evaluate_grounding(answer.text, chunks).passed:
        block("grounding")
    if require_semantic_grounding:
        if answer.is_mock is not False:
            audit(
                "safety.semantic_grounding_failed",
                {"reason": "mock_answer"},
            )
            block("semantic_mock_answer")

        try:
            deadline.check()

            audit(
                "safety.semantic_grounding_started",
                {"chunk_count": len(chunks)},
            )

            verified = _run_semantic_verification(
                answer.text,
                chunks,
                gateway,
                authorized_document_ids,
            )

            # Never release a verification result after the deadline.
            deadline.check()

        except OperationTimeoutError:
            audit(
                "reliability.semantic_grounding_failed",
                {"error_code": "OPERATION_TIMEOUT"},
            )
            block("semantic_timeout")

        except Exception:
            audit(
                "safety.semantic_grounding_failed",
                {"reason": "verification_error"},
            )
            block("semantic_grounding")

        if verified is not True:
            audit(
                "safety.semantic_grounding_failed",
                {"reason": "verification_rejected"},
            )
            block("semantic_grounding")

        audit(
            "safety.semantic_grounding_passed",
            {"passed": True},
        )

    sources_by_document: dict[UUID, RAGSource] = {}

    for chunk in chunks:
        if not evaluate_grounding(answer.text, [chunk]).passed:
            continue

        existing = sources_by_document.get(chunk.document_id)

        if existing is None or chunk.score > existing.score:
            sources_by_document[chunk.document_id] = RAGSource(
                document_id=chunk.document_id,
                score=chunk.score,
                chunk_text=chunk.text,
            )

    if not sources_by_document:
        block("grounding")

    audit(
        "safety.rag_passed",
        {"source_count": len(sources_by_document)},
    )

    return RAGResult(
        answer=answer,
        sources=list(sources_by_document.values()),
    )

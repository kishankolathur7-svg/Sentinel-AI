"""Opt-in safe RAG entrypoint. Call only with server-authorized document IDs."""

from collections.abc import Callable, Collection
from uuid import UUID

from app.core.interfaces import Embedder, LLMGateway, RetrievedChunk
from app.evaluation.grounding_evaluator import evaluate_grounding
from app.rag.answering import answer_with_context
from app.rag.pipeline import retrieve_relevant_chunks
from app.rag.results import RAGResult, RAGSource
from app.reliability.bounded_embedding import (
    BoundedEmbedder,
    ExecutionDeadline,
)
from app.reliability.exceptions import SentinelError
from app.reliability.reliable_llm import ReliableLLMGateway
from app.reliability.retry import RetryConfig
from app.safety.advanced_context import validate_advanced_context
from app.safety.safety_pipeline import safety_pipeline


class RAGSafetyError(SentinelError):
    error_code = "RAG_SAFETY_BLOCKED"
    default_message = "The request could not be answered safely."


def run_safe_rag_workflow(
    query: str,
    embedder: Embedder,
    llm: LLMGateway,
    candidates: list[tuple[RetrievedChunk, list[float]]],
    *,
    authorized_document_ids: Collection[UUID],
    audit: Callable[[str, dict], None],
    limit: int = 5,
) -> RAGResult:
    # Audit callback must persist metadata using trusted actor/task/trace context.
    deadline = ExecutionDeadline(120.0)

    def block(stage: str):
        audit("safety.rag_blocked", {"stage": stage})
        raise RAGSafetyError()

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

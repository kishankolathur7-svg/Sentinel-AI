"""Opt-in safe RAG entrypoint. Call only with server-authorized document IDs."""

from collections.abc import Callable, Collection
from uuid import UUID

from app.core.interfaces import Embedder, LLMGateway, RetrievedChunk
from app.evaluation.grounding_evaluator import evaluate_grounding
from app.rag.answering import answer_with_context
from app.rag.pipeline import retrieve_relevant_chunks
from app.rag.results import RAGResult, RAGSource
from app.reliability.exceptions import SentinelError
from app.reliability.reliable_embedder import ReliableEmbedder
from app.reliability.reliable_llm import ReliableLLMGateway
from app.safety.context_validator import context_validator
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
    def block(stage: str):
        audit("safety.rag_blocked", {"stage": stage})
        raise RAGSafetyError()

    if not safety_pipeline.check_input(query).allowed:
        block("input")
    if any(chunk.document_id not in authorized_document_ids for chunk, _ in candidates):
        block("authorization")
    try:
        chunks = retrieve_relevant_chunks(query, ReliableEmbedder(embedder), candidates, limit)
        if not context_validator.validate_context(chunks).allowed:
            block("context")
        gateway = llm if isinstance(llm, ReliableLLMGateway) else ReliableLLMGateway(llm)
        answer = answer_with_context(query, chunks, gateway)
    except RAGSafetyError:
        raise
    except SentinelError as error:
        audit("reliability.rag_failed", {"error_code": error.error_code})
        raise
    if not safety_pipeline.check_output(answer.text).allowed:
        block("output")
    if not evaluate_grounding(answer.text, chunks).passed:
        block("grounding")
    scores: dict[UUID, float] = {}
    for chunk in chunks:
        scores[chunk.document_id] = max(scores.get(chunk.document_id, 0), chunk.score)
    audit("safety.rag_passed", {"source_count": len(scores)})
    return RAGResult(
        answer=answer, sources=[RAGSource(document_id=k, score=v) for k, v in scores.items()]
    )

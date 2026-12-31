"""Safe document question-answering workflow integrating P2 RAG and P4 safety."""

from app.core.interfaces import Embedder, EmbeddingResponse, RetrievedChunk
from app.rag.answering import answer_with_context
from app.rag.safe_workflow import run_safe_rag_workflow
from app.tools.builtins import extract_document_text
from app.workflows.common import WorkflowContext, WorkflowResult

DEFAULT_RETRIEVAL_LIMIT = 5


class _CachedQueryEmbedder:
    """Single-query memoizing wrapper so retrieval and run_safe_rag_workflow share 1 embedding."""

    def __init__(self, embedder: Embedder, query: str, response: EmbeddingResponse) -> None:
        self._embedder = embedder
        self._query = query
        self._response = response

    def embed(self, text: str) -> EmbeddingResponse:
        if text == self._query:
            return self._response
        return self._embedder.embed(text)


def run_document_qa(context: WorkflowContext) -> WorkflowResult:
    """Answer a question over authorized documents using safe RAG primitives."""
    task = context.task
    document = context.document

    if document is not None and document.owner_id != task.owner_id:
        raise ValueError("Document does not belong to the task owner.")

    # Priority 1: Persistent ChunkRepository -> run_safe_rag_workflow() (single embedding).
    if (
        context.chunk_repository is not None
        and context.embedder is not None
        and context.llm is not None
    ):
        if context.authorized_document_ids is not None:
            authorized_ids = set(context.authorized_document_ids)
        elif document is not None:
            authorized_ids = {document.id}
        else:
            raise ValueError(
                "Trusted authorized_document_ids are required for protected RAG retrieval."
            )

        if not authorized_ids:
            raise ValueError("No authorized document IDs provided for protected RAG retrieval.")

        if context.audit_callback is None:
            raise ValueError("A persistent audit_callback is required for protected RAG execution.")

        question_embedding = context.embedder.embed(task.request)
        doc_filter = document.id if document is not None else None
        stored_chunks = context.chunk_repository.search(
            task.owner_id,
            question_embedding.model,
            question_embedding.vector,
            document_id=doc_filter,
            limit=DEFAULT_RETRIEVAL_LIMIT,
        )

        scoped_candidates = [
            (
                RetrievedChunk(document_id=chunk.document_id, text=chunk.text, score=0.0),
                chunk.embedding,
            )
            for chunk in stored_chunks
            if chunk.document_id in authorized_ids
        ]
        if not scoped_candidates:
            raise ValueError("No authorized document chunks available for retrieval.")

        rag_result = run_safe_rag_workflow(
            query=task.request,
            embedder=_CachedQueryEmbedder(context.embedder, task.request, question_embedding),
            llm=context.llm,
            candidates=scoped_candidates,
            authorized_document_ids=authorized_ids,
            audit=context.audit_callback,
            limit=DEFAULT_RETRIEVAL_LIMIT,
        )
        sources = [
            {"document_id": str(src.document_id), "score": round(src.score, 4)}
            for src in rag_result.sources
        ]
        return WorkflowResult(
            workflow="document_qa",
            intent="document_qa",
            summary=rag_result.answer.text,
            data={
                "model": rag_result.answer.model,
                "source_count": len(sources),
                "protected_rag": True,
            },
            sources=sources,
            is_mock=rag_result.answer.is_mock,
        )

    # Priority 2: Pre-loaded rag_candidates -> run_safe_rag_workflow().
    if context.embedder is not None and context.llm is not None and context.rag_candidates:
        if context.authorized_document_ids is not None:
            authorized_ids = set(context.authorized_document_ids)
        elif document is not None:
            authorized_ids = {document.id}
        else:
            raise ValueError(
                "Trusted authorized_document_ids are required for protected RAG retrieval."
            )

        if not authorized_ids:
            raise ValueError("No authorized document IDs provided for protected RAG retrieval.")

        if context.audit_callback is None:
            raise ValueError("A persistent audit_callback is required for protected RAG execution.")

        scoped_candidates = [
            (
                RetrievedChunk(document_id=chunk.document_id, text=chunk.text, score=0.0),
                chunk.embedding,
            )
            for chunk in stored_chunks
            if chunk.document_id in authorized_ids
        ]
        if not scoped_candidates:
            raise ValueError("No authorized document chunks available for retrieval.")

        rag_result = run_safe_rag_workflow(
            query=task.request,
            embedder=_CachedQueryEmbedder(context.embedder, task.request, question_embedding),
            llm=context.llm,
            candidates=scoped_candidates,
            authorized_document_ids=authorized_ids,
            audit=_audit_persistent,
        )
        sources = [
            {"document_id": str(src.document_id), "score": round(src.score, 4)}
            for src in rag_result.sources
        ]
        return WorkflowResult(
            workflow="document_qa",
            intent="document_qa",
            summary=rag_result.answer.text,
            data={
                "model": rag_result.answer.model,
                "source_count": len(sources),
                "protected_rag": True,
            },
            sources=sources,
            is_mock=rag_result.answer.is_mock,
        )

    # Priority 2: Pre-loaded rag_candidates -> run_safe_rag_workflow().
    if context.embedder is not None and context.llm is not None and context.rag_candidates:
        if context.authorized_document_ids is not None:
            authorized_ids = set(context.authorized_document_ids)
        elif document is not None:
            authorized_ids = {document.id}
        else:
            raise ValueError(
                "Trusted authorized_document_ids are required for protected RAG retrieval."
            )

        if not authorized_ids:
            raise ValueError("No authorized document IDs provided for protected RAG retrieval.")

        if context.audit_callback is None:
            raise ValueError("A persistent audit_callback is required for protected RAG execution.")

        # Enforce strict authorization by restricting candidate chunks to authorized documents.
        scoped_candidates = [
            pair for pair in context.rag_candidates if pair[0].document_id in authorized_ids
        ]
        if not scoped_candidates:
            raise ValueError("No authorized document chunks available for retrieval.")

        rag_result = run_safe_rag_workflow(
            query=task.request,
            embedder=context.embedder,
            llm=context.llm,
            candidates=scoped_candidates,
            authorized_document_ids=authorized_ids,
            audit=context.audit_callback,
            limit=DEFAULT_RETRIEVAL_LIMIT,
        )
        sources = [
            {"document_id": str(src.document_id), "score": round(src.score, 4)}
            for src in rag_result.sources
        ]
        # run_safe_rag_workflow already enforces input/context/output safety and grounding.
        return WorkflowResult(
            workflow="document_qa",
            intent="document_qa",
            summary=rag_result.answer.text,
            data={
                "model": rag_result.answer.model,
                "source_count": len(sources),
                "protected_rag": True,
            },
            sources=sources,
            is_mock=rag_result.answer.is_mock,
        )

    # PENDING P3/P4 INTEGRATION: fallback paths below do NOT run run_safe_rag_workflow()
    # (no full grounding/context protection yet). Replace once P3 provides persistent
    # RetrievedChunk + embedding vectors compatible with run_safe_rag_workflow().
    if context.extra.get("require_safe_rag"):
        raise ValueError(
            "Protected RAG requires authorized candidate chunks and embeddings "
            "for run_safe_rag_workflow()."
        )

    # Priority 2 (pending integration): owner-scoped Retriever + optional LLMGateway.
    if context.retriever is not None:
        retrieved = context.retriever.search(owner_id=task.owner_id, query=task.request, limit=5)
        if document is not None:
            retrieved = [chunk for chunk in retrieved if chunk.document_id == document.id]
        if not retrieved:
            raise ValueError("No relevant authorized document context was found.")

        if context.llm is not None:
            llm_response = answer_with_context(
                query=task.request,
                chunks=retrieved,
                llm=context.llm,
            )
            answer_text = llm_response.text
            is_mock = llm_response.is_mock
            model = llm_response.model
        else:
            answer_text = retrieved[0].text
            is_mock = True
            model = "extractive-fallback"

        safety = context.safety_pipeline.check_output(answer_text)
        if not safety.allowed:
            raise ValueError(f"Generated answer failed safety check: {safety.reason}")

        sources = [
            {"document_id": str(chunk.document_id), "score": round(chunk.score, 4)}
            for chunk in retrieved
        ]
        return WorkflowResult(
            workflow="document_qa",
            intent="document_qa",
            summary=answer_text,
            data={
                "model": model,
                "source_count": len(sources),
                "protected_rag": False,
                "integration_status": "pending_p3_retriever",
            },
            sources=sources,
            is_mock=is_mock,
        )

    # Priority 3 (pending integration): direct extracted text from the authorized document.
    text = context.extracted_text
    if text is None and document is not None and context.document_bytes is not None:
        text = extract_document_text(context.document_bytes, document.content_type)

    if not text or not text.strip():
        raise ValueError("No document context available for question answering.")

    if context.llm is not None and document is not None:
        chunk = RetrievedChunk(document_id=document.id, text=text[:4000], score=1.0)
        llm_response = answer_with_context(query=task.request, chunks=[chunk], llm=context.llm)
        answer_text = llm_response.text
        is_mock = llm_response.is_mock
        model = llm_response.model
    else:
        snippet = " ".join(text.split())[:300]
        answer_text = f"Relevant excerpt from document: {snippet}"
        is_mock = True
        model = "extractive-fallback"

    safety = context.safety_pipeline.check_output(answer_text)
    if not safety.allowed:
        raise ValueError(f"Generated answer failed safety check: {safety.reason}")

    sources = [{"document_id": str(document.id), "score": 1.0}] if document is not None else []
    return WorkflowResult(
        workflow="document_qa",
        intent="document_qa",
        summary=answer_text,
        data={
            "model": model,
            "source_count": len(sources),
            "protected_rag": False,
            "integration_status": "pending_p3_retriever",
        },
        sources=sources,
        is_mock=is_mock,
    )

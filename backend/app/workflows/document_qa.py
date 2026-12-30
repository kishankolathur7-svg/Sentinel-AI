"""Safe document question-answering workflow integrating P2 RAG and P4 safety."""

from app.core.interfaces import RetrievedChunk
from app.rag.answering import answer_with_context
from app.rag.workflow import run_rag_workflow
from app.tools.builtins import extract_document_text
from app.workflows.common import WorkflowContext, WorkflowResult


def run_document_qa(context: WorkflowContext) -> WorkflowResult:
    """Answer a question over authorized documents using safe RAG primitives."""
    task = context.task
    document = context.document

    if document is not None and document.owner_id != task.owner_id:
        raise ValueError("Document does not belong to the task owner.")

    # Priority 1: full embedding + LLM RAG workflow when embedder, LLM, and candidates exist.
    if context.embedder is not None and context.llm is not None and context.rag_candidates:
        # Enforce strict owner isolation by restricting candidate chunks to the task's document.
        scoped_candidates = (
            [pair for pair in context.rag_candidates if pair[0].document_id == document.id]
            if document is not None
            else list(context.rag_candidates)
        )
        if not scoped_candidates:
            raise ValueError("No authorized document chunks available for retrieval.")

        rag_result = run_rag_workflow(
            query=task.request,
            embedder=context.embedder,
            llm=context.llm,
            candidates=scoped_candidates,
        )
        sources = [
            {"document_id": str(src.document_id), "score": round(src.score, 4)}
            for src in rag_result.sources
        ]
        answer_text = rag_result.answer.text
        safety = context.safety_pipeline.check_output(answer_text)
        if not safety.allowed:
            raise ValueError(f"Generated answer failed safety check: {safety.reason}")

        return WorkflowResult(
            workflow="document_qa",
            intent="document_qa",
            summary=answer_text,
            data={"model": rag_result.answer.model, "source_count": len(sources)},
            sources=sources,
            is_mock=rag_result.answer.is_mock,
        )

    # Priority 2: owner-scoped Retriever + optional LLMGateway.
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
            data={"model": model, "source_count": len(sources)},
            sources=sources,
            is_mock=is_mock,
        )

    # Priority 3: direct extracted text from the authorized document.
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
        data={"model": model, "source_count": len(sources)},
        sources=sources,
        is_mock=is_mock,
    )

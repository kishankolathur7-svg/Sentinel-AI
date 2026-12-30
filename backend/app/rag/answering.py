"""Generate answers using retrieved document context and an LLM."""

from app.core.interfaces import LLMGateway, LLMResponse, RetrievedChunk
from app.prompts.rag_prompt import build_rag_prompt


def answer_with_context(
    query: str,
    chunks: list[RetrievedChunk],
    llm: LLMGateway,
) -> LLMResponse:
    """Generate a grounded answer using retrieved document context."""

    if not query.strip():
        raise ValueError("Query cannot be empty")

    if not chunks:
        raise ValueError("At least one context chunk is required")

    if not any(chunk.text.strip() for chunk in chunks):
        raise ValueError("Retrieved context cannot be empty")

    prompt = build_rag_prompt(
        query=query,
        chunks=chunks,
    )

    response = llm.generate(prompt)

    if not response.text.strip():
        raise ValueError("LLM returned an empty answer")

    return response

"""Generate answers using retrieved document context and an LLM."""

from app.core.interfaces import LLMGateway, LLMResponse, RetrievedChunk
from app.prompts.rag_prompt import build_rag_prompt


def answer_with_context(
    query: str,
    chunks: list[RetrievedChunk],
    llm: LLMGateway,
) -> LLMResponse:
    """Build a grounded prompt and send it to the language model."""

    prompt = build_rag_prompt(
        query=query,
        chunks=chunks,
    )

    return llm.generate(prompt)

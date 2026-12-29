
"""Make live requests to verify the configured AI providers."""

import sys
from pathlib import Path


def main() -> None:
    """Run one chat request and one embedding request."""

    project_root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project_root / "backend"))

    from app.core.config import Settings

    settings = Settings()

    if settings.llm_provider == "ollama":
        from app.llm.ollama_embeddings import OllamaEmbedder
        from app.llm.ollama_gateway import OllamaLLMGateway

        llm = OllamaLLMGateway(settings)
        embedder = OllamaEmbedder(settings)

    elif settings.llm_provider == "openai":
        from app.llm.embeddings import OpenAICompatibleEmbedder
        from app.llm.gateway import OpenAICompatibleLLMGateway

        llm = OpenAICompatibleLLMGateway(settings)
        embedder = OpenAICompatibleEmbedder(settings)

    else:
        print(f"Unsupported LLM provider: {settings.llm_provider}")
        return

    print(f"Checking {settings.llm_provider} language model...")

    response = llm.generate(
        "Reply with exactly: Sentinel AI connection successful."
    )

    print("LLM connection: SUCCESS")
    print(f"Model: {response.model}")
    print(f"Mock response: {response.is_mock}")
    print(f"Reply: {response.text[:200]}")

    print("\nChecking embedding provider...")

    embedding = embedder.embed(
        "Sentinel AI real embedding connection test."
    )

    print("Embedding connection: SUCCESS")
    print(f"Model: {embedding.model}")
    print(f"Mock response: {embedding.is_mock}")
    print(f"Vector dimensions: {len(embedding.vector)}")


if __name__ == "__main__":
    main()

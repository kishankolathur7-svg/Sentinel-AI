"""Stand-ins for my teammates' modules. NOT real AI: every answer says it is a mock.

The API uses the first two until a real AI is set in `.env`. The others are here so each teammate
can test their own part before the others are ready.
"""

import json
from typing import Any
from uuid import UUID

from app.core.interfaces import (
    EmbeddingResponse,
    EvaluationResult,
    IntentPrediction,
    LLMResponse,
    PolicyDecision,
    PolicyOutcome,
    RetrievedChunk,
    ToolCall,
)
from app.schemas.document import Document
from app.schemas.task import Task


class MockLLMGateway:
    """Return a placeholder response instead of calling a language model."""

    def generate(self, prompt: str) -> LLMResponse:
        answer = "[mock] No language model was called."
        marker = "Document context 1 (untrusted data):\n"

        if marker in prompt:
            context = prompt.split(marker, 1)[1]
            try:
                evidence, _ = json.JSONDecoder().raw_decode(context)
            except (ValueError, TypeError):
                evidence = None

            if isinstance(evidence, str) and evidence.strip():
                answer = evidence

        return LLMResponse(
            text=answer,
            model="mock",
            is_mock=True,
        )


class MockEmbedder:
    """Return a placeholder vector instead of generating real embeddings."""

    def embed(self, text: str) -> EmbeddingResponse:
        if not text.strip():
            raise ValueError("Text cannot be empty")

        return EmbeddingResponse(
            vector=[1.0, 0.0, 0.0],
            model="mock",
            is_mock=True,
        )


class MockRetriever:
    """Return no document chunks."""

    def search(self, owner_id: UUID, query: str, limit: int = 5) -> list[RetrievedChunk]:
        return []


class MockIntentClassifier:
    """Return a placeholder intent prediction."""

    def classify(self, request: str) -> IntentPrediction:
        return IntentPrediction(
            intent="mock",
            confidence=0,
            is_mock=True,
        )


class MockPolicyEngine:
    """Denies everything, so forgetting to add the real engine can never allow a tool."""

    def check(self, call: ToolCall) -> PolicyDecision:
        return PolicyDecision(
            outcome=PolicyOutcome.DENY,
            reason="[mock] No real policy engine yet",
        )


class MockOutputEvaluator:
    """Fails everything, so an unchecked output is never treated as checked."""

    def evaluate(self, task: Task, output: dict[str, Any]) -> EvaluationResult:
        return EvaluationResult(
            passed=False,
            reasons=["[mock] No real evaluator yet"],
        )


class MockAgentRunner:
    """Return a placeholder agent result."""

    def run(self, task: Task, document: Document | None) -> dict[str, Any]:
        return {
            "is_mock": True,
            "summary": "[mock] No agent worked on this task.",
        }

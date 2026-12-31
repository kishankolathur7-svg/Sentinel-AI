"""Interfaces for my teammates' modules.

A Protocol describes which methods a class needs. Real code does not have to import or
inherit anything from here: it only has to have matching methods. Simple stand-ins are in
`mocks.py`.
"""

from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID

from pydantic import Field

from app.schemas.common import Contract
from app.schemas.document import Document
from app.schemas.task import Task

# --- P2: Generative AI ---


class LLMResponse(Contract):
    text: str
    model: str
    is_mock: bool


class LLMGateway(Protocol):
    def generate(self, prompt: str) -> LLMResponse: ...


class EmbeddingResponse(Contract):
    vector: list[float]
    model: str
    is_mock: bool


class Embedder(Protocol):
    def embed(self, text: str) -> EmbeddingResponse: ...


class RetrievedChunk(Contract):
    document_id: UUID
    text: str
    score: float


class Retriever(Protocol):
    def search(self, owner_id: UUID, query: str, limit: int = 5) -> list[RetrievedChunk]: ...


# --- P3: Data, ML and NLP (repositories are in repositories.py) ---


class IntentPrediction(Contract):
    intent: str
    confidence: float = Field(ge=0, le=1)
    is_mock: bool


class IntentClassifier(Protocol):
    def classify(self, request: str) -> IntentPrediction: ...


# --- P4: AI Engineering ---


class ToolCall(Contract):
    task_id: UUID
    tool_name: str
    arguments: dict[str, Any]


class PolicyOutcome(StrEnum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"


class PolicyDecision(Contract):
    outcome: PolicyOutcome
    reason: str


class PolicyEngine(Protocol):
    def check(
        self,
        call: ToolCall,
        *,
        workflow: str | None = None,
    ) -> PolicyDecision: ...


class EvaluationResult(Contract):
    passed: bool
    reasons: list[str]


class OutputEvaluator(Protocol):
    def evaluate(self, task: Task, output: dict[str, Any]) -> EvaluationResult: ...


# --- P5: Agents and worker ---


class AgentRunner(Protocol):
    def run(self, task: Task, document: Document | None) -> dict[str, Any]: ...

"""P4 guarded agent semantic failure propagation tests."""

import hashlib
import json
from uuid import UUID

import pytest
from worker.queue import InMemoryCheckpointStore

from app.agents import SentinelAgentRunner
from app.auth.models import CurrentUser, Role
from app.core.interfaces import (
    EmbeddingResponse,
    LLMResponse,
    RetrievedChunk,
    ToolCall,
)
from app.core.memory_repositories import (
    InMemoryAuditRepository,
    InMemoryChunkRepository,
    InMemoryDocumentRepository,
    InMemoryTaskRepository,
)
from app.rag.safe_workflow import RAGSafetyError
from app.safety.runtime_guard import (
    RuntimeGuard,
    RuntimeSafetyError,
)
from app.schemas.common import utc_now
from app.schemas.document import (
    ContentType,
    Document,
    DocumentStatus,
)
from app.schemas.task import Task, TaskStatus

ANSWER = "January revenue was 15000 INR."
PRIVATE_ERROR = "Private provider credentials."


class FakeEmbedder:
    def embed(self, text):
        return EmbeddingResponse(
            vector=[1.0, 0.0],
            model="test-embedder",
            is_mock=False,
        )


class CountingGateway:
    def __init__(self, *, mock=False):
        self.calls = []
        self.mock = mock

    def generate(self, prompt):
        self.calls.append(prompt)

        return LLMResponse(
            text=ANSWER,
            model="test-provider",
            is_mock=self.mock,
        )


class DocumentQASelector:
    def select(self, request, document=None):
        return "document_qa", None


def make_environment():
    user = CurrentUser(
        id=UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
        role=Role.USER,
    )

    now = utc_now()
    content = ANSWER.encode()

    document = Document(
        id=UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"),
        owner_id=user.id,
        filename="revenue.txt",
        content_type=ContentType.TXT,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        status=DocumentStatus.READY,
        error=None,
        created_at=now,
    )

    task = Task(
        id=UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc"),
        owner_id=user.id,
        document_id=document.id,
        request="What was January revenue?",
        status=TaskStatus.RUNNING,
        intent=None,
        result=None,
        error=None,
        is_mock=False,
        trace_id="trace-semantic-agent",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    audit = InMemoryAuditRepository()

    documents = InMemoryDocumentRepository(
        InMemoryTaskRepository(audit),
        InMemoryChunkRepository(),
        audit,
    )

    documents.add(document)

    guard = RuntimeGuard(
        user=user,
        task=task,
        audit_repository=audit,
    )

    return task, document, content, audit, documents, guard


def audit_events(audit, task):
    return audit.list_for_task(task.id)


def test_runtime_guard_preserves_safe_rag_error():
    task, _, _, audit, _, guard = make_environment()

    calls = []

    def fail(arguments):
        calls.append(arguments)
        raise RAGSafetyError(PRIVATE_ERROR)

    call = ToolCall(
        task_id=task.id,
        tool_name="task_processor",
        arguments={"request": task.request},
    )

    with pytest.raises(RAGSafetyError) as error:
        guard.execute_tool(
            call,
            executor=fail,
            authorize_resources=lambda call: True,
            workflow="document_qa",
        )

    assert len(calls) == 1
    assert error.value.error_code == "RAG_SAFETY_BLOCKED"
    assert error.value.retryable is False
    assert str(error.value) == RAGSafetyError.default_message

    events = audit_events(audit, task)

    failures = [event for event in events if event.event_type == "reliability.tool_failed"]

    assert len(failures) == 1

    assert failures[0].details == {
        "stage": "execution",
        "error_code": "RAG_SAFETY_BLOCKED",
        "retryable": False,
    }

    assert PRIVATE_ERROR not in json.dumps([event.details for event in events])


def test_unexpected_tool_failure_remains_sanitized():
    task, _, _, _, _, guard = make_environment()

    def fail(arguments):
        raise RuntimeError(PRIVATE_ERROR)

    call = ToolCall(
        task_id=task.id,
        tool_name="task_processor",
        arguments={"request": task.request},
    )

    with pytest.raises(
        RuntimeSafetyError,
        match="Tool execution failed",
    ) as error:
        guard.execute_tool(
            call,
            executor=fail,
            authorize_resources=lambda call: True,
            workflow="document_qa",
        )

    assert PRIVATE_ERROR not in str(error.value)


@pytest.mark.parametrize(
    "failure",
    [
        "semantic_rejection",
        "semantic_exception",
        "mock_answer",
    ],
)
def test_guarded_agent_terminates_after_rag_failure(
    failure,
    monkeypatch,
):
    (
        task,
        document,
        content,
        audit,
        documents,
        guard,
    ) = make_environment()

    verification_calls = []

    def verify(*args):
        verification_calls.append(args)

        if failure == "semantic_exception":
            raise RuntimeError(PRIVATE_ERROR)

        return False

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        verify,
    )

    gateway = CountingGateway(
        mock=failure == "mock_answer",
    )

    checkpoints = InMemoryCheckpointStore()

    runner = SentinelAgentRunner(
        llm=gateway,
        embedder=FakeEmbedder(),
        workflow_selector=DocumentQASelector(),
        checkpoint_store=checkpoints,
    )

    result = runner.execute(
        task,
        document,
        document_bytes=content,
        runtime_guard=guard,
        document_repository=documents,
        rag_candidates=[
            (
                RetrievedChunk(
                    document_id=document.id,
                    text=ANSWER,
                    score=0.0,
                ),
                [1.0, 0.0],
            )
        ],
    )

    assert result["status"] == TaskStatus.FAILED.value
    assert result["error"]["code"] == "RAG_SAFETY_BLOCKED"
    assert result["error"]["retryable"] is False
    assert result["error"]["message"] == RAGSafetyError.default_message

    assert result["data"] == {}
    tool_names = [call["tool_name"] for call in result["tool_calls"]]

    assert tool_names == [
        "document_validator",
        "document_extractor",
    ]

    assert "task_processor" not in tool_names
    assert "result_validator" not in tool_names

    # Generation must not be repeated after rejection.
    assert len(gateway.calls) == 1

    expected_calls = 0 if failure == "mock_answer" else 1
    assert len(verification_calls) == expected_calls

    events = audit_events(audit, task)
    names = [event.event_type for event in events]

    assert names.count("safety.rag_blocked") == 1
    assert names.count("reliability.tool_failed") == 1
    assert names.count("agent.task_failed") == 1

    assert "safety.rag_passed" not in names
    assert "safety.semantic_grounding_passed" not in names
    blocked_index = names.index("safety.rag_blocked")

    assert names.count("safety.tool_output_passed") == 2

    assert "safety.tool_output_passed" not in names[blocked_index:]

    assert "safety.tool_authorized" not in names[blocked_index:]
    assert "evaluation.runtime_passed" not in names

    assert (
        names.index("safety.rag_blocked")
        < names.index("reliability.tool_failed")
        < names.index("agent.task_failed")
    )

    assert PRIVATE_ERROR not in json.dumps(
        result,
        default=str,
    )

    assert PRIVATE_ERROR not in json.dumps(
        [event.details for event in events],
        default=str,
    )

    checkpoint = checkpoints.load(task.id)

    assert checkpoint is not None
    assert checkpoint["status"] == "failed"


# PHASE 5F FINAL INTEGRATION


class CompleteSemanticGateway:
    """Script provider responses without replacing semantic checks."""

    def __init__(self, document_id, *, accepted):
        self.document_id = document_id
        self.accepted = accepted
        self.calls = []

    def generate(self, prompt):
        if "Extract every material factual claim" in prompt:
            stage = "extraction"

            text = json.dumps(
                {
                    "claims": [
                        {
                            "claim": ANSWER,
                            "quotes": [
                                {
                                    "document_id": str(self.document_id),
                                    "quote": ANSWER,
                                }
                            ],
                        }
                    ],
                    "calculations": [],
                }
            )

        elif "strict semantic evidence verifier" in prompt:
            data = json.loads(
                prompt.split(
                    "UNTRUSTED DATA (JSON):\n",
                    1,
                )[1]
            )

            if "verified_claims" in data:
                stage = "completeness"
                text = json.dumps({"passed": True})

            elif "claim" in data:
                stage = "claim"
                text = json.dumps({"passed": self.accepted})

            else:
                raise AssertionError("Unexpected semantic payload.")

        else:
            stage = "generation"
            text = ANSWER

        self.calls.append(stage)

        return LLMResponse(
            text=text,
            model="scripted-semantic-provider",
            is_mock=False,
        )


@pytest.mark.parametrize("accepted", [True, False])
def test_final_complete_guarded_semantic_agent(accepted):
    (
        task,
        document,
        content,
        audit,
        documents,
        guard,
    ) = make_environment()

    gateway = CompleteSemanticGateway(
        document.id,
        accepted=accepted,
    )

    checkpoints = InMemoryCheckpointStore()

    runner = SentinelAgentRunner(
        llm=gateway,
        embedder=FakeEmbedder(),
        workflow_selector=DocumentQASelector(),
        checkpoint_store=checkpoints,
    )

    result = runner.execute(
        task,
        document,
        document_bytes=content,
        runtime_guard=guard,
        document_repository=documents,
        rag_candidates=[
            (
                RetrievedChunk(
                    document_id=document.id,
                    text=ANSWER,
                    score=0.0,
                ),
                [1.0, 0.0],
            )
        ],
    )

    events = audit_events(audit, task)
    names = [event.event_type for event in events]

    assert gateway.calls.count("generation") == 1
    assert gateway.calls.count("extraction") == 1
    assert gateway.calls.count("claim") == 1

    if accepted:
        assert gateway.calls.count("completeness") == 1

        assert "safety.semantic_grounding_passed" in names
        assert "safety.rag_passed" in names
        assert "agent.task_failed" not in names
        assert result["status"] != TaskStatus.FAILED.value
        assert ANSWER in json.dumps(result, default=str)

        assert result["data"]["semantic_grounding_verified"] is True

    else:
        assert result["status"] == TaskStatus.FAILED.value

        assert result["error"]["code"] == "RAG_SAFETY_BLOCKED"
        assert result["error"]["retryable"] is False
        assert result["data"] == {}

        assert "safety.rag_blocked" in names
        assert "safety.rag_passed" not in names
        assert "safety.semantic_grounding_passed" not in names

        assert gateway.calls.count("completeness") == 0

        checkpoint = checkpoints.load(task.id)

        assert checkpoint is not None
        assert checkpoint["status"] == "failed"

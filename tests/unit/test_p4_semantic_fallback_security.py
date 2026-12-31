"""P4 security tests for protected document QA fallback prevention."""

import hashlib
from uuid import uuid4

import pytest

from app.core.interfaces import (
    EmbeddingResponse,
    LLMResponse,
    RetrievedChunk,
)
from app.rag.contracts import StoredChunk
from app.rag.safe_workflow import RAGSafetyError
from app.schemas.common import utc_now
from app.schemas.document import (
    ContentType,
    Document,
    DocumentStatus,
)
from app.schemas.task import Task, TaskStatus
from app.workflows.common import WorkflowContext
from app.workflows.document_qa import run_document_qa

ANSWER = "Sentinel-AI runs safe workflows."


class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    def embed(self, text):
        self.calls += 1
        return EmbeddingResponse(
            vector=[1.0, 0.0],
            model="test-embedder",
            is_mock=True,
        )


class FakeLLM:
    def __init__(self, *, mock=False):
        self.mock = mock
        self.calls = []

    def generate(self, prompt):
        self.calls.append(prompt)
        return LLMResponse(
            text=ANSWER,
            model="test-provider",
            is_mock=self.mock,
        )


class FakeChunkRepository:
    def __init__(self, chunks):
        self.chunks = chunks
        self.calls = []

    def search(
        self,
        owner_id,
        embedding_model,
        question,
        *,
        document_id,
        limit,
    ):
        self.calls.append((owner_id, embedding_model, document_id))
        return self.chunks[:limit]


class ForbiddenRetriever:
    def __init__(self):
        self.calls = 0

    def search(self, **kwargs):
        self.calls += 1
        raise AssertionError("Legacy retrieval must never execute.")


def make_context(*, persistent=False, mock=False):
    owner_id = uuid4()
    now = utc_now()
    content = ANSWER.encode()

    document = Document(
        id=uuid4(),
        owner_id=owner_id,
        filename="sample.txt",
        content_type=ContentType.TXT,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        status=DocumentStatus.READY,
        error=None,
        created_at=now,
    )

    task = Task(
        id=uuid4(),
        owner_id=owner_id,
        document_id=document.id,
        request="What does Sentinel-AI do?",
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=False,
        trace_id="trace-semantic-security",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    events = []

    context = WorkflowContext(
        task=task,
        document=document,
        document_bytes=content,
        extracted_text=ANSWER,
        llm=FakeLLM(mock=mock),
        embedder=FakeEmbedder(),
        retriever=ForbiddenRetriever(),
        authorized_document_ids={document.id},
        audit_callback=lambda event, details: events.append((event, details)),
        extra={
            "require_safe_rag": True,
            "require_semantic_grounding": True,
        },
    )

    if persistent:
        context.chunk_repository = FakeChunkRepository(
            [
                StoredChunk(
                    document_id=document.id,
                    ordinal=0,
                    text=ANSWER,
                    embedding=[1.0, 0.0],
                    embedding_model="test-embedder",
                )
            ]
        )
    else:
        context.rag_candidates = [
            (
                RetrievedChunk(
                    document_id=document.id,
                    text=ANSWER,
                    score=0.0,
                ),
                [1.0, 0.0],
            )
        ]

    return context, events


def assert_no_release(events):
    names = [name for name, _ in events]

    assert "safety.rag_passed" not in names
    assert "safety.semantic_grounding_passed" not in names


@pytest.mark.parametrize(
    "missing",
    ["embedder", "llm", "candidates"],
)
def test_missing_dependencies_block_fallback(missing):
    context, events = make_context()

    if missing == "candidates":
        context.rag_candidates = []
    else:
        setattr(context, missing, None)

    with pytest.raises(ValueError, match="Protected RAG"):
        run_document_qa(context)

    assert context.retriever.calls == 0

    if context.llm is not None:
        assert context.llm.calls == []

    assert_no_release(events)


def test_semantic_requirement_alone_blocks_fallback():
    context, events = make_context()

    context.extra = {
        "require_semantic_grounding": True,
        "require_safe_rag": False,
    }

    context.rag_candidates = []

    with pytest.raises(ValueError, match="Protected RAG"):
        run_document_qa(context)

    assert context.retriever.calls == 0
    assert context.llm.calls == []
    assert_no_release(events)


def test_direct_text_fallback_is_blocked():
    context, events = make_context()

    context.rag_candidates = []
    context.retriever = None

    with pytest.raises(ValueError, match="Protected RAG"):
        run_document_qa(context)

    assert context.llm.calls == []
    assert_no_release(events)


@pytest.mark.parametrize(
    "key",
    [
        "require_safe_rag",
        "require_semantic_grounding",
    ],
)
@pytest.mark.parametrize(
    "value",
    [None, 0, 1, "true", "false", [], {}],
)
def test_invalid_configuration_rejected(key, value):
    context, events = make_context()

    context.extra[key] = value

    with pytest.raises(
        ValueError,
        match="Invalid protected RAG configuration",
    ):
        run_document_qa(context)

    assert context.embedder.calls == 0
    assert context.llm.calls == []
    assert context.retriever.calls == 0
    assert_no_release(events)


@pytest.mark.parametrize("persistent", [False, True])
def test_missing_authorization_blocks_provider(persistent):
    context, events = make_context(
        persistent=persistent,
    )

    context.document = None
    context.authorized_document_ids = None

    with pytest.raises(
        ValueError,
        match="authorized_document_ids",
    ):
        run_document_qa(context)

    assert context.embedder.calls == 0
    assert context.llm.calls == []
    assert context.retriever.calls == 0
    assert_no_release(events)


@pytest.mark.parametrize("persistent", [False, True])
def test_empty_authorization_blocks_provider(persistent):
    context, events = make_context(
        persistent=persistent,
    )

    context.authorized_document_ids = set()

    with pytest.raises(
        ValueError,
        match="No authorized document IDs",
    ):
        run_document_qa(context)

    assert context.embedder.calls == 0
    assert context.llm.calls == []
    assert context.retriever.calls == 0
    assert_no_release(events)


@pytest.mark.parametrize("persistent", [False, True])
def test_unauthorized_chunks_block_generation(persistent):
    context, events = make_context(
        persistent=persistent,
    )

    context.authorized_document_ids = {uuid4()}

    with pytest.raises(
        ValueError,
        match="No authorized document chunks",
    ):
        run_document_qa(context)

    assert context.llm.calls == []
    assert context.retriever.calls == 0
    assert_no_release(events)


@pytest.mark.parametrize("persistent", [False, True])
def test_missing_audit_blocks_provider(persistent):
    context, events = make_context(
        persistent=persistent,
    )

    context.audit_callback = None

    with pytest.raises(
        ValueError,
        match="audit_callback",
    ):
        run_document_qa(context)

    assert context.embedder.calls == 0
    assert context.llm.calls == []
    assert context.retriever.calls == 0
    assert_no_release(events)


@pytest.mark.parametrize("persistent", [False, True])
def test_mock_answer_rejected_in_protected_mode(
    persistent,
    monkeypatch,
):
    context, events = make_context(
        persistent=persistent,
        mock=True,
    )

    def forbidden_verification(*args, **kwargs):
        pytest.fail("Mock answer reached semantic verification.")

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        forbidden_verification,
    )

    with pytest.raises(RAGSafetyError):
        run_document_qa(context)

    assert context.retriever.calls == 0

    assert (
        "safety.rag_blocked",
        {"stage": "semantic_mock_answer"},
    ) in events

    assert_no_release(events)


@pytest.mark.parametrize("persistent", [False, True])
def test_failed_verification_never_falls_back(
    persistent,
    monkeypatch,
):
    context, events = make_context(
        persistent=persistent,
    )

    verification_calls = []

    def reject(answer, chunks, gateway, authorized_ids):
        verification_calls.append((answer, chunks, authorized_ids))
        return False

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        reject,
    )

    with pytest.raises(RAGSafetyError):
        run_document_qa(context)

    assert len(verification_calls) == 1
    assert context.retriever.calls == 0

    assert (
        "safety.rag_blocked",
        {"stage": "semantic_grounding"},
    ) in events

    assert_no_release(events)


@pytest.mark.parametrize("persistent", [False, True])
def test_verified_result_has_correct_metadata(
    persistent,
    monkeypatch,
):
    context, events = make_context(
        persistent=persistent,
    )

    verification_calls = []

    def accept(answer, chunks, gateway, authorized_ids):
        verification_calls.append(answer)

        assert all(chunk.document_id in authorized_ids for chunk in chunks)

        return True

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        accept,
    )

    result = run_document_qa(context)

    assert verification_calls == [ANSWER]
    assert result.summary == ANSWER
    assert result.is_mock is False
    assert result.data["protected_rag"] is True
    assert result.data["semantic_grounding_verified"] is True
    assert context.retriever.calls == 0

    names = [name for name, _ in events]

    assert names.index("safety.semantic_grounding_passed") < names.index("safety.rag_passed")


@pytest.mark.parametrize("persistent", [False, True])
def test_legacy_mode_does_not_claim_semantic_verification(
    persistent,
    monkeypatch,
):
    context, events = make_context(
        persistent=persistent,
        mock=True,
    )

    context.extra = {}

    def forbidden_verification(*args, **kwargs):
        pytest.fail("Legacy mode unexpectedly invoked semantic verification.")

    monkeypatch.setattr(
        "app.rag.safe_workflow._run_semantic_verification",
        forbidden_verification,
    )

    result = run_document_qa(context)

    assert result.data["protected_rag"] is True
    assert result.data["semantic_grounding_verified"] is False

    names = [name for name, _ in events]

    assert "safety.rag_passed" in names
    assert "safety.semantic_grounding_passed" not in names

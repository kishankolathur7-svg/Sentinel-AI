import hashlib
from uuid import uuid4

import pytest

from app.core.interfaces import EmbeddingResponse, IntentPrediction, LLMResponse, RetrievedChunk
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus
from app.workflows import (
    WorkflowContext,
    WorkflowSelector,
    run_csv_analysis,
    run_document_qa,
    run_document_summarization,
    run_general_task,
    run_report_generation,
    run_unsupported_intent,
)


class FakeIntentClassifier:
    def __init__(self, intent: str, confidence: float = 0.95, is_mock: bool = False) -> None:
        self._prediction = IntentPrediction(intent=intent, confidence=confidence, is_mock=is_mock)

    def classify(self, request: str) -> IntentPrediction:
        return self._prediction


class FakeEmbedder:
    def embed(self, text: str) -> EmbeddingResponse:
        return EmbeddingResponse(vector=[1.0, 0.0], model="fake-embed", is_mock=True)


class FakeLLM:
    def generate(self, prompt: str) -> LLMResponse:
        return LLMResponse(
            text="Sentinel-AI runs safe workflows.",
            model="fake-llm",
            is_mock=True,
        )


def make_task_and_doc(
    request: str,
    content: bytes = b"Sentinel-AI helps teams run safe AI workflows.",
    content_type: ContentType = ContentType.TXT,
):
    owner_id = uuid4()
    now = utc_now()
    doc = Document(
        id=uuid4(),
        owner_id=owner_id,
        filename="sample.csv" if content_type == ContentType.CSV else "sample.txt",
        content_type=content_type,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        status=DocumentStatus.READY,
        error=None,
        created_at=now,
    )
    task = Task(
        id=uuid4(),
        owner_id=owner_id,
        document_id=doc.id,
        request=request,
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-wf",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )
    return task, doc, content


def test_workflow_selector_uses_classifier_and_blocks_unsupported():
    task, csv_doc, _ = make_task_and_doc("Analyze this", content_type=ContentType.CSV)
    selector = WorkflowSelector(intent_classifier=FakeIntentClassifier("csv_analysis"))
    wf, pred = selector.select(task.request, csv_doc)
    assert wf == "csv_analysis"
    assert pred is not None and pred.confidence == 0.95

    wf_bad, _ = selector.select("Please delete database tables now", csv_doc)
    assert wf_bad == "unsupported"

    # CSV analysis without a CSV document resolves to unsupported.
    wf_mismatch, _ = selector.select("Analyze this", None)
    assert wf_mismatch == "unsupported"


def test_workflow_selector_rule_fallbacks():
    _, txt_doc, _ = make_task_and_doc("test")
    _, csv_doc, _ = make_task_and_doc("test", content_type=ContentType.CSV)
    selector = WorkflowSelector()

    assert selector.select("Summarize this document", txt_doc)[0] == "document_summarization"
    assert selector.select("What is the policy?", txt_doc)[0] == "document_qa"
    assert selector.select("Analyze the uploaded CSV", csv_doc)[0] == "csv_analysis"
    assert selector.select("Generate an executive report", txt_doc)[0] == "report_generation"
    assert selector.select("Explain zero trust")[0] == "general_task"


def test_document_qa_uses_rag_and_filters_to_authorized_document():
    task, doc, content = make_task_and_doc("What does Sentinel-AI do?")
    other_doc_id = uuid4()
    audit_events: list[tuple[str, dict]] = []
    candidates = [
        (
            RetrievedChunk(document_id=other_doc_id, text="Secret from other user", score=0.0),
            [1.0, 0.0],
        ),
        (
            RetrievedChunk(document_id=doc.id, text="Sentinel-AI runs safe workflows.", score=0.0),
            [1.0, 0.0],
        ),
    ]
    ctx = WorkflowContext(
        task=task,
        document=doc,
        document_bytes=content,
        embedder=FakeEmbedder(),
        llm=FakeLLM(),
        rag_candidates=candidates,
        authorized_document_ids={doc.id},
        audit_callback=lambda event_type, details: audit_events.append((event_type, details)),
    )

    result = run_document_qa(ctx)
    assert result.workflow == "document_qa"
    assert result.summary == "Sentinel-AI runs safe workflows."
    assert result.sources == [{"document_id": str(doc.id), "score": 1.0}]
    assert result.is_mock is True
    assert any(event_type == "safety.rag_passed" for event_type, _ in audit_events)


def test_document_summarization_extractive_and_llm():
    task, doc, content = make_task_and_doc(
        "Summarize this document",
        content=b"First sentence here. Second sentence here. Third sentence here. Fourth.",
    )
    fallback_result = run_document_summarization(
        WorkflowContext(task=task, document=doc, document_bytes=content)
    )
    assert fallback_result.is_mock is True
    assert "First sentence here" in fallback_result.summary

    llm_result = run_document_summarization(
        WorkflowContext(task=task, document=doc, document_bytes=content, llm=FakeLLM())
    )
    assert llm_result.summary == "Sentinel-AI runs safe workflows."


def test_csv_analysis_and_report_generation_workflows():
    csv_bytes = b"product,price\nA,10\nB,20\nC,30\n"
    task, doc, content = make_task_and_doc(
        "Analyze sales CSV",
        content=csv_bytes,
        content_type=ContentType.CSV,
    )
    csv_result = run_csv_analysis(WorkflowContext(task=task, document=doc, document_bytes=content))
    assert csv_result.workflow == "csv_analysis"
    assert csv_result.is_mock is False
    assert csv_result.data["numeric_summary"]["price"]["mean"] == 20.0

    report_result = run_report_generation(
        WorkflowContext(task=task, document=doc, document_bytes=content)
    )
    assert report_result.workflow == "report_generation"
    assert "## Key Findings" in report_result.data["markdown"]


def test_csv_workflow_rejects_non_csv():
    task, txt_doc, content = make_task_and_doc("Analyze this", content_type=ContentType.TXT)
    with pytest.raises(ValueError, match="text/csv"):
        run_csv_analysis(WorkflowContext(task=task, document=txt_doc, document_bytes=content))


def test_unsupported_and_general_task_workflows():
    task, _, _ = make_task_and_doc("Delete database")
    unsupported = run_unsupported_intent(WorkflowContext(task=task))
    assert unsupported.data["rejected"] is True

    general = run_general_task(WorkflowContext(task=task))
    assert general.is_mock is True
    assert general.workflow == "general_task"


def test_document_qa_uses_chunk_repository_with_single_embedding():
    from app.rag.contracts import StoredChunk

    class CountingEmbedder:
        def __init__(self) -> None:
            self.calls = 0

        def embed(self, text: str) -> EmbeddingResponse:
            self.calls += 1
            return EmbeddingResponse(vector=[1.0, 0.0], model="fake-embed", is_mock=True)

    class FakeChunkRepository:
        def __init__(self, items: list[StoredChunk]) -> None:
            self.items = items
            self.received_document_id = None
            self.received_owner_id = None

        def search(self, owner_id, embedding_model, question, *, document_id, limit):
            self.received_owner_id = owner_id
            self.received_document_id = document_id
            return self.items[:limit]

    task, doc, content = make_task_and_doc("What does Sentinel-AI do?")
    other_doc_id = uuid4()
    embedder = CountingEmbedder()
    repo = FakeChunkRepository(
        [
            StoredChunk(
                document_id=other_doc_id,
                ordinal=0,
                text="Unauthorized chunk from another document.",
                embedding=[1.0, 0.0],
                embedding_model="fake-embed",
            ),
            StoredChunk(
                document_id=doc.id,
                ordinal=0,
                text="Sentinel-AI runs safe workflows.",
                embedding=[1.0, 0.0],
                embedding_model="fake-embed",
            ),
        ]
    )
    audit_events: list[tuple[str, dict]] = []

    result = run_document_qa(
        WorkflowContext(
            task=task,
            document=doc,
            document_bytes=content,
            embedder=embedder,
            llm=FakeLLM(),
            chunk_repository=repo,
            authorized_document_ids={doc.id},
            audit_callback=lambda event_type, details: audit_events.append((event_type, details)),
        )
    )

    assert result.workflow == "document_qa"
    assert result.data["protected_rag"] is True
    assert result.summary == "Sentinel-AI runs safe workflows."
    assert result.sources == [{"document_id": str(doc.id), "score": 1.0}]
    assert repo.received_owner_id == task.owner_id
    assert repo.received_document_id == doc.id
    # Query must be embedded exactly once (reused inside run_safe_rag_workflow).
    assert embedder.calls == 1
    assert any(event_type == "safety.rag_passed" for event_type, _ in audit_events)


def test_document_qa_fails_closed_without_authorized_document_ids():
    from app.rag.contracts import StoredChunk

    class DummyChunkRepository:
        def search(self, owner_id, embedding_model, question, *, document_id, limit):
            return [
                StoredChunk(
                    document_id=uuid4(),
                    ordinal=0,
                    text="Should never be trusted without authorized_document_ids.",
                    embedding=[1.0, 0.0],
                    embedding_model="fake-embed",
                )
            ]

    task, _, _ = make_task_and_doc("What does Sentinel-AI do?")
    task = task.model_copy(update={"document_id": None})

    with pytest.raises(ValueError, match="authorized_document_ids"):
        run_document_qa(
            WorkflowContext(
                task=task,
                document=None,
                embedder=FakeEmbedder(),
                llm=FakeLLM(),
                chunk_repository=DummyChunkRepository(),
                authorized_document_ids=None,
                audit_callback=lambda event_type, details: None,
            )
        )


def test_document_qa_fails_closed_without_audit_callback():
    from app.rag.contracts import StoredChunk

    class DummyChunkRepository:
        def search(self, owner_id, embedding_model, question, *, document_id, limit):
            return [
                StoredChunk(
                    document_id=doc.id,
                    ordinal=0,
                    text="Sentinel-AI runs safe workflows.",
                    embedding=[1.0, 0.0],
                    embedding_model="fake-embed",
                )
            ]

    task, doc, content = make_task_and_doc("What does Sentinel-AI do?")

    with pytest.raises(ValueError, match="audit_callback"):
        run_document_qa(
            WorkflowContext(
                task=task,
                document=doc,
                document_bytes=content,
                embedder=FakeEmbedder(),
                llm=FakeLLM(),
                chunk_repository=DummyChunkRepository(),
                authorized_document_ids={doc.id},
                audit_callback=None,
            )
        )

"""Vector search: the best pieces first, and only from files of the right person."""

import hashlib
import random
from uuid import uuid4

import pytest

from app.agents import SentinelAgentRunner
from app.core.interfaces import EmbeddingResponse, PolicyDecision, PolicyOutcome
from app.data.chunk_retriever import ChunkRetriever
from app.rag.contracts import ChunkRecord
from app.rag.vector_basics import calculate_cosine_similarity
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus

MODEL = "test-model"
ALICE, BOB = uuid4(), uuid4()
CONTENT = b"Sales were 40 in June"


class FakeEmbedder:
    """Looks for three words."""

    def embed(self, text):
        vector = [float(word in text.lower()) for word in ("sales", "holiday", "salary")]
        return EmbeddingResponse(vector=[*vector, 0.01], model=MODEL, is_mock=False)


class AllowAllPolicy:
    def check(self, call):
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="allowed in test")


@pytest.fixture
def repos(app):
    return app.state.repositories


@pytest.fixture
def add_file(repos):
    def _add(owner_id, pieces, model=MODEL):
        document = Document(
            id=uuid4(),
            owner_id=owner_id,
            filename="notes.txt",
            content_type=ContentType.TXT,
            size_bytes=len(CONTENT),
            sha256=hashlib.sha256(CONTENT).hexdigest(),
            status=DocumentStatus.READY,
            error=None,
            created_at=utc_now(),
        )
        repos.documents.add(document)
        records = [
            ChunkRecord(
                document_id=document.id,
                ordinal=number,
                text=text,
                embedding=embedding,
                embedding_model=model,
            )
            for number, (text, embedding) in enumerate(pieces)
        ]
        repos.chunks.replace(document, records)
        return document

    return _add


@pytest.fixture
def search(repos):
    def _search(question, *, owner_id=ALICE, model=MODEL, document_id=None, limit=10):
        found = repos.chunks.search(owner_id, model, question, document_id=document_id, limit=limit)
        return [chunk.text for chunk in found]

    return _search


def test_the_most_similar_piece_comes_first(add_file, search):
    add_file(
        ALICE, [("opposite", [-1, 0]), ("near", [0.9, 0.1]), ("same", [5, 0]), ("far", [0, 1])]
    )

    assert search([1.0, 0.0]) == ["same", "near", "far", "opposite"]
    assert search([1.0, 0.0], limit=2) == ["same", "near"]


def test_it_finds_the_same_as_comparing_every_piece(add_file, search):
    numbers = random.Random(1)  # noqa: S311
    pieces = [(str(n), [numbers.uniform(-1, 1) for _ in range(8)]) for n in range(200)]
    add_file(ALICE, pieces[:120])
    add_file(ALICE, pieces[120:])
    question = [numbers.uniform(-1, 1) for _ in range(8)]

    best = sorted(pieces, key=lambda p: calculate_cosine_similarity(question, p[1]), reverse=True)

    assert search(question) == [text for text, _ in best[:10]]


def test_files_of_other_people_are_never_found(add_file, search):
    secret = add_file(BOB, [("bob's secret", [1, 0])])
    add_file(ALICE, [("alice's note", [0, 1])])

    assert search([1.0, 0.0]) == ["alice's note"]
    assert search([1.0, 0.0], document_id=secret.id) == []
    assert search([1.0, 0.0], owner_id=uuid4()) == []


def test_only_the_chosen_file_is_searched(add_file, search):
    first = add_file(ALICE, [("first", [1, 0])])
    add_file(ALICE, [("second", [1, 0])])

    assert search([1.0, 0.0], document_id=first.id) == ["first"]


def test_pieces_of_another_model_are_left_out(add_file, search):
    add_file(ALICE, [("other model", [1, 0])], model="old-model")
    add_file(ALICE, [("other length", [1, 0, 0])])
    add_file(ALICE, [("right", [0, 1])])

    assert search([1.0, 0.0]) == ["right"]


def test_a_piece_of_only_zeros_comes_last(add_file, search):
    add_file(ALICE, [("zeros", [0, 0]), ("opposite", [-1, 0])])

    assert search([1.0, 0.0]) == ["opposite", "zeros"]


def test_a_deleted_file_is_not_found_any_more(repos, add_file, search):
    document = add_file(ALICE, [("gone", [1, 0])])
    repos.documents.delete(document.id, ALICE)

    assert search([1.0, 0.0]) == []


def test_the_retriever_gives_scores_and_only_own_files(repos, add_file):
    embed = FakeEmbedder().embed
    add_file(BOB, [("salary of bob", embed("salary").vector)])
    add_file(ALICE, [("holiday plan", embed("holiday").vector), ("sales", embed("sales").vector)])
    retriever = ChunkRetriever(FakeEmbedder(), repos.chunks)

    found = retriever.search(ALICE, "show my sales")

    assert found[0].text == "sales"
    assert found[0].score == pytest.approx(1)
    assert "salary of bob" not in [chunk.text for chunk in retriever.search(ALICE, "salary")]


def test_the_agent_answers_from_saved_pieces(repos, add_file):
    embed = FakeEmbedder().embed
    document = add_file(ALICE, [("Sales were 40 in June", embed("sales").vector)])
    now = utc_now()
    task = Task(
        id=uuid4(),
        owner_id=ALICE,
        document_id=document.id,
        request="What were the sales?",
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="t",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )
    runner = SentinelAgentRunner(
        policy_engine=AllowAllPolicy(), retriever=ChunkRetriever(FakeEmbedder(), repos.chunks)
    )

    outcome = runner.execute(task, document, document_bytes=CONTENT)

    assert outcome["workflow"] == "document_qa"
    assert outcome["status"] == TaskStatus.SUCCEEDED.value
    assert outcome["summary"] == "Sales were 40 in June"

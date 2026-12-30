"""Tests for document processing and embedding generation."""

from io import BytesIO

import pytest
from reportlab.pdfgen import canvas

from app.core.interfaces import EmbeddingResponse
from app.rag.document_processing import process_document
from app.schemas.document import ContentType


class FakeEmbedder:
    """Return predictable embeddings for testing."""

    def embed(self, text: str) -> EmbeddingResponse:
        return EmbeddingResponse(
            vector=[0.1, 0.2, 0.3],
            model="test-model",
            is_mock=True,
        )


class FakeBatchEmbedder:
    """Fake provider that records batch embedding requests."""

    def __init__(self):
        self.batch_calls = []

    def embed(self, text: str) -> EmbeddingResponse:
        return EmbeddingResponse(
            vector=[0.1, 0.2, 0.3],
            model="test-model",
            is_mock=True,
        )

    def embed_many(self, texts: list[str]) -> list[EmbeddingResponse]:
        self.batch_calls.append(texts)

        return [
            EmbeddingResponse(
                vector=[float(index), 0.2, 0.3],
                model="batch-test-model",
                is_mock=True,
            )
            for index, _ in enumerate(texts)
        ]


class IncorrectBatchEmbedder:
    """Fake provider that returns an incorrect number of embeddings."""

    def embed(self, text: str) -> EmbeddingResponse:
        return EmbeddingResponse(
            vector=[0.1, 0.2, 0.3],
            model="test-model",
            is_mock=True,
        )

    def embed_many(self, texts: list[str]) -> list[EmbeddingResponse]:
        return []


def create_pdf(text: str) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer)
    pdf.drawString(100, 750, text)
    pdf.save()
    return buffer.getvalue()


def test_process_txt_document():
    content = b"Python is a programming language."

    results = process_document(
        content=content,
        content_type=ContentType.TXT,
        embedder=FakeEmbedder(),
    )

    assert len(results) == 1
    assert results[0].text == "Python is a programming language."
    assert results[0].vector == [0.1, 0.2, 0.3]
    assert results[0].embedding_model == "test-model"
    assert results[0].is_mock is True


def test_process_csv_document():
    content = b"name,role\nAlice,Engineer"

    results = process_document(
        content=content,
        content_type=ContentType.CSV,
        embedder=FakeEmbedder(),
    )

    assert len(results) == 1
    assert "Alice | Engineer" in results[0].text


def test_process_pdf_document():
    content = create_pdf("Hello Sentinel AI")

    results = process_document(
        content=content,
        content_type=ContentType.PDF,
        embedder=FakeEmbedder(),
    )

    assert len(results) == 1
    assert "Hello Sentinel AI" in results[0].text


def test_process_empty_document():
    results = process_document(
        content=b"",
        content_type=ContentType.TXT,
        embedder=FakeEmbedder(),
    )

    assert results == []


def test_process_document_creates_multiple_chunks():
    content = b"one two three four five six"

    results = process_document(
        content=content,
        content_type=ContentType.TXT,
        embedder=FakeEmbedder(),
        chunk_size=3,
        overlap=1,
    )

    assert len(results) == 3
    assert results[0].ordinal == 0
    assert results[1].ordinal == 1
    assert results[2].ordinal == 2


def test_process_document_rejects_invalid_chunk_settings():
    with pytest.raises(ValueError, match="chunk_size must be positive"):
        process_document(
            content=b"Hello",
            content_type=ContentType.TXT,
            embedder=FakeEmbedder(),
            chunk_size=0,
        )


def test_csv_headers_are_preserved_in_every_chunk():
    content = b"region,sales\nNorth,100\nSouth,200\nEast,300\nWest,400"

    results = process_document(
        content=content,
        content_type=ContentType.CSV,
        embedder=FakeEmbedder(),
        chunk_size=5,
        overlap=0,
    )

    assert len(results) > 1

    for chunk in results:
        assert "region | sales" in chunk.text


def test_process_document_uses_embedding_batches():
    content = " ".join(f"word{index}" for index in range(70)).encode()

    embedder = FakeBatchEmbedder()

    results = process_document(
        content=content,
        content_type=ContentType.TXT,
        embedder=embedder,
        chunk_size=1,
        overlap=0,
        batch_size=32,
    )

    assert len(results) == 70

    # 70 chunks should be processed in batches of 32, 32 and 6.
    assert [len(batch) for batch in embedder.batch_calls] == [32, 32, 6]

    assert results[0].ordinal == 0
    assert results[-1].ordinal == 69

    assert results[0].embedding_model == "batch-test-model"
    assert results[0].is_mock is True


def test_process_document_preserves_chunk_order_with_batches():
    content = b"alpha beta gamma delta"

    embedder = FakeBatchEmbedder()

    results = process_document(
        content=content,
        content_type=ContentType.TXT,
        embedder=embedder,
        chunk_size=1,
        overlap=0,
        batch_size=2,
    )

    assert [chunk.text for chunk in results] == [
        "alpha",
        "beta",
        "gamma",
        "delta",
    ]

    assert [chunk.ordinal for chunk in results] == [0, 1, 2, 3]
    assert [len(batch) for batch in embedder.batch_calls] == [2, 2]


def test_process_document_rejects_incorrect_batch_response():
    content = b"one two three"

    with pytest.raises(
        ValueError,
        match="incorrect number of embeddings",
    ):
        process_document(
            content=content,
            content_type=ContentType.TXT,
            embedder=IncorrectBatchEmbedder(),
            chunk_size=1,
            overlap=0,
        )


def test_process_document_rejects_invalid_batch_size():
    with pytest.raises(ValueError, match="batch_size must be positive"):
        process_document(
            content=b"Hello world",
            content_type=ContentType.TXT,
            embedder=FakeEmbedder(),
            batch_size=0,
        )

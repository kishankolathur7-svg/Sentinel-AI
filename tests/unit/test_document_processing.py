from io import BytesIO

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
    import pytest

    with pytest.raises(ValueError, match="chunk_size must be positive"):
        process_document(
            content=b"Hello",
            content_type=ContentType.TXT,
            embedder=FakeEmbedder(),
            chunk_size=0,
        )

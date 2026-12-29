"""Process uploaded documents into text chunks with embeddings."""

from dataclasses import dataclass

from app.core.interfaces import Embedder
from app.rag.chunking import chunk_text
from app.rag.extraction import extract_csv, extract_pdf, extract_txt
from app.schemas.document import ContentType


@dataclass(frozen=True)
class ProcessedChunk:
    """A document text chunk and its generated embedding."""

    ordinal: int
    text: str
    vector: list[float]
    embedding_model: str
    is_mock: bool


def process_document(
    content: bytes,
    content_type: ContentType,
    embedder: Embedder,
    chunk_size: int = 500,
    overlap: int = 50,
) -> list[ProcessedChunk]:
    """Extract, split and embed an uploaded document."""

    if content_type == ContentType.TXT:
        extracted_text = extract_txt(content)

    elif content_type == ContentType.CSV:
        extracted_text = extract_csv(content)

    elif content_type == ContentType.PDF:
        extracted_text = extract_pdf(content)

    else:
        raise ValueError("Unsupported document content type")

    chunks = chunk_text(
        extracted_text,
        chunk_size=chunk_size,
        overlap=overlap,
    )

    processed_chunks = []

    for ordinal, chunk in enumerate(chunks):
        embedding = embedder.embed(chunk)

        processed_chunks.append(
            ProcessedChunk(
                ordinal=ordinal,
                text=chunk,
                vector=embedding.vector,
                embedding_model=embedding.model,
                is_mock=embedding.is_mock,
            )
        )

    return processed_chunks

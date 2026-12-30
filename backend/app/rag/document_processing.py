"""Process uploaded documents into text chunks with embeddings."""

from dataclasses import dataclass

from app.core.interfaces import Embedder, EmbeddingResponse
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


def _chunk_csv_text(
    text: str,
    chunk_size: int,
    overlap: int,
) -> list[str]:
    """Split CSV text while preserving its header in every chunk."""

    lines = text.splitlines()

    if not lines:
        return []

    header = lines[0].strip()
    data_lines = [line.strip() for line in lines[1:] if line.strip()]

    if not header:
        return chunk_text(text, chunk_size, overlap)

    if not data_lines:
        return [header]

    chunks = []
    current_lines = []
    current_words = 0

    for line in data_lines:
        line_words = len(line.split())

        if current_lines and current_words + line_words > chunk_size:
            chunks.append("\n".join([header, *current_lines]))

            # Retain overlapping data rows, but always repeat the header.
            overlap_lines = []
            overlap_words = 0

            for previous_line in reversed(current_lines):
                previous_words = len(previous_line.split())

                if overlap_words + previous_words > overlap:
                    break

                overlap_lines.insert(0, previous_line)
                overlap_words += previous_words

            current_lines = overlap_lines
            current_words = overlap_words

        current_lines.append(line)
        current_words += line_words

    if current_lines:
        chunks.append("\n".join([header, *current_lines]))

    return chunks


def _embed_chunks(
    chunks: list[str],
    embedder: Embedder,
    batch_size: int,
) -> list[EmbeddingResponse]:
    """Generate embeddings in batches when the provider supports it."""

    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    embed_many = getattr(embedder, "embed_many", None)

    if not callable(embed_many):
        return [embedder.embed(chunk) for chunk in chunks]

    embeddings = []

    for start in range(0, len(chunks), batch_size):
        batch = chunks[start : start + batch_size]
        batch_embeddings = embed_many(batch)

        if len(batch_embeddings) != len(batch):
            raise ValueError("Embedding provider returned an incorrect number of embeddings")

        embeddings.extend(batch_embeddings)

    return embeddings


def process_document(
    content: bytes,
    content_type: ContentType,
    embedder: Embedder,
    chunk_size: int = 500,
    overlap: int = 50,
    batch_size: int = 32,
) -> list[ProcessedChunk]:
    """Extract, split and embed an uploaded document."""

    if content_type == ContentType.TXT:
        extracted_text = extract_txt(content)
        chunks = chunk_text(extracted_text, chunk_size, overlap)

    elif content_type == ContentType.CSV:
        extracted_text = extract_csv(content)
        chunks = _chunk_csv_text(extracted_text, chunk_size, overlap)

    elif content_type == ContentType.PDF:
        extracted_text = extract_pdf(content)
        chunks = chunk_text(extracted_text, chunk_size, overlap)

    else:
        raise ValueError("Unsupported document content type")

    if not chunks:
        return []

    embeddings = _embed_chunks(
        chunks=chunks,
        embedder=embedder,
        batch_size=batch_size,
    )

    return [
        ProcessedChunk(
            ordinal=ordinal,
            text=chunk,
            vector=embedding.vector,
            embedding_model=embedding.model,
            is_mock=embedding.is_mock,
        )
        for ordinal, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True))
    ]

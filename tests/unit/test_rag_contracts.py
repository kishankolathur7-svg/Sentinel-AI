from uuid import uuid4

from app.rag.contracts import ChunkRecord, StoredChunk


def test_chunk_record_stores_document_chunk():
    document_id = uuid4()

    chunk = ChunkRecord(
        document_id=document_id,
        ordinal=0,
        text="Python is a programming language.",
        embedding=[0.1, 0.2, 0.3],
        embedding_model="test-model",
    )

    assert chunk.document_id == document_id
    assert chunk.ordinal == 0
    assert chunk.text == "Python is a programming language."
    assert chunk.embedding == [0.1, 0.2, 0.3]
    assert chunk.embedding_model == "test-model"


def test_stored_chunk_returns_document_chunk():
    document_id = uuid4()

    chunk = StoredChunk(
        document_id=document_id,
        ordinal=1,
        text="Sentinel AI uses RAG.",
        embedding=[0.4, 0.5, 0.6],
        embedding_model="test-model",
    )

    assert chunk.document_id == document_id
    assert chunk.ordinal == 1
    assert chunk.text == "Sentinel AI uses RAG."
    assert chunk.embedding == [0.4, 0.5, 0.6]
    assert chunk.embedding_model == "test-model"

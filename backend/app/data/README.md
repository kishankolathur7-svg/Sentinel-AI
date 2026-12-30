# data

**Owner:** P3 (P1 wrote the first version)

**What goes here:** Data access code: the PostgreSQL versions of the repositories.

**Expected interface:** `TaskRepository`, `DocumentRepository`, `AuditRepository` in `backend/app/core/repositories.py`

**Notes:** The in-memory versions in `backend/app/core/memory_repositories.py` must behave the same.
The API tests run on both.

## Vector search

`ChunkRepository.search()` finds the pieces of a person's files that are most similar to a question.
`FileAnswers` uses it for every answer. `ChunkRetriever` is the `Retriever` for P5's agent; nothing
creates one yet, because the worker has no embedder.

- It only reads files of the given owner. `_select_chunks()` is the one place that decides this.
- It compares every piece of that owner, so it always finds the best ones. An index such as HNSW can
  miss some, and needs one fixed embedding length.
- It needs the `vector` extension (migration 0010).

Measured on 31 December 2026 on one computer, with 2,000 own pieces among 20,000 and embeddings of
1,536 numbers: 0.06 seconds. Reading and comparing them in Python took 1.9 seconds.

**For P5:** `Retriever.search()` has no `document_id`. For a task about one file, `document_qa` takes
the 5 best pieces of all files and then keeps those of that file, so it can end up with none.

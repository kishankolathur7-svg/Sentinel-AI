# rag

**Owner:** P2

**What goes here:** Document chunking, embeddings and retrieval.

**Expected interface:** `Retriever` in `backend/app/core/interfaces.py`

**Notes:** Always filter by `owner_id`, so one user's search never finds another user's text.

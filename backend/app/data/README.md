# data

**Owner:** P3

**What goes here:** Data access code: the PostgreSQL versions of the repositories.

**Expected interface:** `TaskRepository`, `DocumentRepository`, `AuditRepository` in `backend/app/core/repositories.py`

**Notes:** The in-memory versions in `backend/app/core/memory_repositories.py` show the expected behaviour, and `tests/unit/test_memory_repositories.py` tests it.

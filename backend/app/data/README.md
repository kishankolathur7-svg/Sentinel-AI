# data

**Owner:** P3 (P1 wrote the first version)

**What goes here:** Data access code: the PostgreSQL versions of the repositories.

**Expected interface:** `TaskRepository`, `DocumentRepository`, `AuditRepository` in `backend/app/core/repositories.py`

**Notes:** The in-memory versions in `backend/app/core/memory_repositories.py` must behave the same.
The API tests run on both.

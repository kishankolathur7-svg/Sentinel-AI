# audit

**Owner:** P3

**What goes here:** Audit storage and, later, the hash chain.

**Expected interface:** `AuditRepository` in `backend/app/core/repositories.py`

**Notes:** `AuditEvent.previous_hash` and `AuditEvent.event_hash` are null until the hash chain is built.

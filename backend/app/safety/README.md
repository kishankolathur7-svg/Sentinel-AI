# safety

**Owner:** P4

**What goes here:** Policy checks and approvals.

**Expected interface:** `PolicyEngine` in `backend/app/core/interfaces.py`

**Notes:** `check()` must run before every tool call. It returns ALLOW, DENY or NEEDS_APPROVAL.

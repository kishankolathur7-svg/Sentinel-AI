# audit

**Owner:** P3

**What goes here:** `hash_chain.py` makes secret changes to the audit log visible.

**Expected interface:** `AuditRepository` in `backend/app/core/repositories.py`

## How it works

Every event gets a `sequence` (1, 2, 3, ...), the `previous_hash` and its own `event_hash`: a SHA-256
fingerprint of all its data and the previous hash. Changing, removing or moving one event breaks the
chain at that place. `GET /audit/verify` calculates everything again and shows the first problem.

There is one chain for all events. While one transaction saves events, other writers wait
(`pg_advisory_xact_lock`), so two events can never get the same number. Measured on 31 December 2026
on one computer: about 550 events per second with 10 writers, and 2.4 seconds to check 100,000 events.

## What it cannot see

- **The newest events were deleted, or the whole chain was calculated again.** For this, write down
  `last_hash` somewhere outside this database and send it as `known_hash` later.
- **Events from before the chain** have no hash. They are counted as `unprotected`.
- **False events that the server itself saved.** The chain proves that nothing changed afterwards.

**Notes:** Different from the handbook, to be agreed: there is one chain instead of a `stream_id`, and
`step_id` and `status` do not exist. The table `audit_checkpoints` is for signed hashes. Nothing uses
it yet, because the team must first choose who keeps the signing key.

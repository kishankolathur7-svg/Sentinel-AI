# database

**Owner:** P3 (P1 wrote the first version)

**What goes here:** `tables.py` describes the tables and `engine.py` makes the connection pool.

**Expected interface:** none that the routes call directly.

**Notes:** The tables are in the schema `app`, not `public`, so Supabase's own web API does not
publish them. The database refuses to change or delete `audit_events`.

The API uses `documents`, `tasks` and `audit_events`. The other tables are ready for their owners,
and no code uses them yet.

Different from the handbook, to be agreed with P3:

- `task_documents` is missing, because a task has one `document_id`.
- `idempotency_keys` is missing, because the key is a column of `tasks`.
- `chunks.embedding` is a plain list of numbers, because its length depends on the embedding model.
  The search turns it into a `vector` of pgvector (see `backend/app/data/README.md`).
- `users` is a copy of the people in Supabase (`auth.users`). The database updates it at every login.
  With Docker it stays empty. `owner_id` and `actor_id` hold the same id, but have no foreign key, so
  tasks and audit events stay when an account is deleted.
- `audit_events` has a `sequence`, but no `stream_id`, `step_id` or `status`: there is one hash chain
  for all events (see `backend/app/audit/README.md`).

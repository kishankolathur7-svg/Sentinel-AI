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
- `chunks` has no `embedding` column until P2 chooses the embedding model.
- `owner_id` and `actor_id` do not point to `users` until real login fills that table.
- `audit_events` has no `stream_id`, `sequence`, `step_id` or `status` yet. The hash chain needs them.

# database

**Owner:** P3 (P1 wrote the first version)

**What goes here:** `tables.py` describes the tables and `engine.py` makes the connection pool.

**Expected interface:** none that the routes call directly.

**Notes:** The tables are in the schema `app`, not `public`, so Supabase's own web API does not
publish them. A test checks this. The database refuses to change or delete `audit_events`.

| Tables | Used by |
| --- | --- |
| `documents`, `chunks`, `tasks`, `audit_events`, `users`, `admins`, `auditors` | The API |
| `jobs`, `checkpoints` | P5's worker |
| `p4_execution_approvals` | P4's one-time approvals. Nothing adds rows yet |
| `approvals`, `task_steps`, `artifacts`, `audit_checkpoints` | Nothing yet |

## Transactions

- Everything that belongs together is saved in one transaction: a task and its audit events, or a file
  and its status. If one part fails, nothing is saved.
- Lock in this order, so that two transactions never wait for each other: file or job, task, then the
  audit log (`_save_events`) as the last step.
- `chunks.replace()` locks the file, so two servers can read the same file at the same moment.

## Speed

`scripts/benchmark_database.py` measures the queries with a large, temporary database. Results on 31
December 2026 on one computer, with 5,000 people, 200,000 tasks and 1,000,000 audit events:

| Query | Before migration 0012 | After |
| --- | --- | --- |
| Audit log: search an id | 163 ms | 0.9 ms |
| Audit log: search a trace id | 94 ms | 0.6 ms |
| Audit log: a type without events | 87 ms | 0.7 ms |
| Admin: blocked requests in a year | 103 ms | 2.0 ms |
| Start of the API: tasks left behind | 58 ms | 0.6 ms |
| Worker: make jobs | 44 ms | 0.5 ms |

All other queries took less than 10 ms before and after. The price of the new indexes: saving audit
events is about 4% slower, and the indexes of that table need twice the space.

**Limits:** the search in a person's files compares all their pieces, so it grows with their number: 12
ms for 1,000 pieces, 44 ms for 5,000 and 248 ms for 20,000 (768 numbers each). All audit events wait for
one lock, so about 600 can be saved each second.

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

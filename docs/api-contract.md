# Sentinel AI API contract

Status: **Week 1 draft, for the team to review.** Owner: P1.

> The handbook was not available when Week 1 was written. `GET /audit/events` follows it, but the
> older routes and the "Planned" list below still need to be compared with it.

- Base path: `/api/v1`
- Interactive docs: `/docs` (the exact schemas are generated from `backend/app/schemas`)
- All ids are UUIDs. All times are UTC ISO-8601, for example `2026-01-31T09:30:00Z`.
- Empty values are sent as `null`. They are never left out.

## Login

Send `Authorization: Bearer <token>` with every request except `/health`.

The API checks the signature, issuer, audience and expiry. The user id comes only from the
token's `sub` claim. The role comes only from `app_metadata.role` and is `user`, `auditor` or
`admin`. A missing or unknown role counts as `user`.

**Every role sees only its own tasks and documents.** Asking for someone else's item returns 404,
exactly as if it did not exist. Auditors and admins can also read everyone's audit events, but not
the tasks and files behind them.

## Built

| Method and path | Success | What it does |
|---|---|---|
| `GET /health` | 200 | Is the API running? No login needed. |
| `POST /documents` | 201 `Document` | Upload form field `file`. CSV, PDF or TXT, up to 10 MB (10,485,760 bytes). The AI reads it afterwards. |
| `GET /documents/{id}` | 200 `Document` | File details, not the file itself. |
| `POST /tasks` | 202 `Task` | Start a task. Needs an `Idempotency-Key` header. |
| `GET /tasks` | 200 `TaskPage` | Your tasks, newest first. Options: `status`, `cursor`, `limit` (1 to 100, default 20). |
| `GET /tasks/{id}` | 200 `Task` | One task. |
| `GET /audit/events` | 200 `AuditEventPage` | Everyone's audit events, newest first. Auditors and admins only. |
| `POST /dev/login` | 200 | **Development only.** Test login for `alice`, `bob`, `auditor` or `admin`. Does not exist when `DEV_AUTH_ENABLED` is false. |

### Create a task

```http
POST /api/v1/tasks
Authorization: Bearer <token>
Idempotency-Key: 6f0c1d9e-6f43-4b53-9a5e-0b7f3a4c8f11
Content-Type: application/json

{"request": "Find the average sales per month", "document_id": null}
```

`Idempotency-Key` stops double-clicks and retries from making two tasks:

- same key and same data: returns the first task again (202)
- same key and different data: 409 `IDEMPOTENCY_CONFLICT`
- keys are separate for each user

### Task

```json
{
  "id": "0b9f6c1e-58c3-4e7e-9d0b-0f3a0c0f9a11",
  "owner_id": "00000000-0000-4000-8000-000000000001",
  "document_id": null,
  "request": "Find the average sales per month",
  "status": "QUEUED",
  "intent": null,
  "result": null,
  "error": null,
  "is_mock": true,
  "trace_id": "4c1f0d6a5f0e4b7f8a53b6f2f5f1c0aa",
  "created_at": "2026-01-31T09:30:00Z",
  "updated_at": "2026-01-31T09:30:00Z",
  "completed_at": null
}
```

`status` is one of `QUEUED`, `RUNNING`, `WAITING_APPROVAL`, `CANCEL_REQUESTED`, `SUCCEEDED`,
`FAILED`, `CANCELLED`.

`is_mock` is true when no real AI is set up. The screen shows a "Mock" label whenever it is true.

A new task answers with `QUEUED`. Ask for it again until `completed_at` is not null. A task with a
file is answered from that file; without one, from all files of that person. `result` then holds:

```json
{
  "answer": "Sales were highest in May.",
  "model": "the model that answered",
  "sources": [{"document_id": "0b9f6c1e-58c3-4e7e-9d0b-0f3a0c0f9a11", "filename": "sales.csv", "score": 0.82}]
}
```

A `FAILED` task has an `error` in the shared error format, with one of these codes:

| Code | Meaning |
|---|---|
| `NO_FILES` | This person has no files that the AI could read |
| `NO_TEXT_IN_FILE` | For example a scanned PDF |
| `FILE_UNREADABLE` | Damaged, locked with a password, or a TXT file that is not UTF-8 |
| `FILE_MISSING` | The file is not on this server |
| `NOTHING_FOUND` | No part of the files fits the question |
| `AI_UNAVAILABLE` | The AI did not answer. `retryable` is true. |
| `OUTPUT_BLOCKED` | The answer did not pass P4's safety check, for example because it holds an email address or a card number. The answer is not kept. |
| `INTERRUPTED` | The server stopped. `retryable` is true. |
| `INTERNAL_ERROR` | Bug on the server |

### Audit events

`GET /audit/events` accepts these options. All of them can be left out.

| Option | Meaning |
|---|---|
| `type` | Exact event type, for example `task.created` |
| `task_id` | Events of one task |
| `from`, `to` | Time range with a time zone. `from` is included, `to` is not. |
| `cursor`, `limit` | As for tasks (1 to 100, default 20) |

The API records `document.uploaded`, `document.processed`, `document.failed`, `task.created`,
`task.started`, `task.succeeded`, `task.failed`, `safety.input_passed`, `safety.input_blocked` and
`safety.output_blocked` today. `actor_id` is null when the server did it by itself. Never put
secrets, request text, answers or file contents in `details`, because every auditor can read them.

A task and its events are saved in one database transaction, so neither exists without the other. A
blocked request makes no task, only the event `safety.input_blocked`. The events of a blocked request
or answer list the rules that matched in `details.violations`. The person only sees that it was
blocked.

Different from the handbook, to be agreed with P3: there is no `status` option because `AuditEvent`
has no status yet, and the handbook calls the upload event `document.ingested`.

### Next page

If `next_cursor` is not null, send it back as `?cursor=...` to get the next page. Treat it as an
opaque value: do not build or change it yourself.

## Errors

Every error looks like this. `trace_id` is also in the `X-Trace-Id` response header.

```json
{"error": {"code": "NOT_FOUND", "message": "Task not found", "trace_id": "4c1f...", "retryable": false}}
```

| Status | Code | Meaning |
|---|---|---|
| 400 | `CURSOR_INVALID` | The page cursor was changed or damaged |
| 401 | `AUTH_TOKEN_MISSING`, `AUTH_TOKEN_INVALID`, `AUTH_TOKEN_EXPIRED` | Log in again |
| 403 | `FORBIDDEN` | Your role does not allow this (for example a normal user opening the audit log) |
| 404 | `NOT_FOUND` | Missing, or belongs to someone else |
| 405 | `METHOD_NOT_ALLOWED` | Wrong HTTP method |
| 409 | `IDEMPOTENCY_CONFLICT` | Key already used for different data |
| 413 | `FILE_TOO_LARGE` | Over 10 MB |
| 415 | `FILE_TYPE_NOT_ALLOWED` | Not a real CSV, PDF or TXT file |
| 422 | `VALIDATION_ERROR`, `FILE_EMPTY`, `FILE_NAME_INVALID` | Something in the request is wrong |
| 422 | `SAFETY_INPUT_BLOCKED` | The request did not pass P4's safety check. No task was made. |
| 500 | `INTERNAL_ERROR` | Bug on the server. Search the logs for the `trace_id`. |
| 503 | `AUTH_UNAVAILABLE`, `DATABASE_UNAVAILABLE` | Login service or database unreachable. `retryable` is true. |

## Planned (not built)

Suggested paths only. Please check them against the handbook.

| Method and path | Needs |
|---|---|
| `POST /tasks/{id}/cancel` | P5 |
| `GET /tasks/{id}/events` (live updates, SSE) | P5 |
| `GET /tasks/{id}/audit` (audit timeline) | P3 |
| `GET /audit/export` (CSV export) | P3 |
| `GET /approvals` | P4 |
| `POST /approvals/{id}/decision` | P4 |
| `GET /metrics` (Analytics page) | P3 |

The `Approval`, `AuditEvent` and `Metrics` schemas already exist in `backend/app/schemas`.

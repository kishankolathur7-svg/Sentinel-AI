# Sentinel AI API contract

Owner: P1. The "Built" part describes what the code does today. The "Planned" list is only a
suggestion.

> The handbook was not available when the first routes were written. `GET /audit/events` follows it,
> but the other routes and the "Planned" list still need to be compared with it.

- Base path: `/api/v1`
- Interactive docs: `/docs` (the exact schemas are generated from `backend/app/schemas`)
- All ids are UUIDs. All times are UTC ISO-8601, for example `2026-01-31T09:30:00Z`.
- Empty values are sent as `null`. They are never left out.

## Login

Send `Authorization: Bearer <token>` with every request except `/health`.

The API checks the signature, issuer, audience and expiry. The user id comes only from the
token's `sub` claim. The role comes only from `app_metadata.role` and is `user`, `auditor` or
`admin`. A missing or unknown role counts as `user`.
The database sets it for the emails in the tables `admins` and `auditors` (see README.md).

**Every role sees only its own tasks and documents.** Asking for someone else's item returns 404,
exactly as if it did not exist. Auditors and admins can also read everyone's audit events, but not
the tasks and files behind them. `GET /audit/problems` also gives them the name or email of the
person. Only admins see the list of accounts and change roles.

## Built

| Method and path | Success | What it does |
|---|---|---|
| `GET /health` | 200 | Is the API running? No login needed. |
| `POST /documents` | 201 `Document` | Upload form field `file`. CSV, PDF or TXT, up to 10 MB (10,485,760 bytes). The AI reads it afterwards. |
| `GET /documents` | 200 `DocumentPage` | Your files, newest first. Options: `status`, `cursor`, `limit` (1 to 100, default 20). |
| `GET /documents/{id}` | 200 `Document` | File details, not the file itself. |
| `GET /documents/{id}/file` | 200 | The file itself, as a download. |
| `POST /documents/{id}/read` | 202 `Document` | Let the AI try again to read a file. Does nothing if it is `READY`. |
| `DELETE /documents/{id}` | 204 | Delete a file for good. |
| `POST /tasks` | 202 `Task` | Start a task. Needs an `Idempotency-Key` header. |
| `GET /tasks` | 200 `TaskPage` | Your tasks, newest first. Options: `status`, `cursor`, `limit` (1 to 100, default 20). |
| `GET /tasks/{id}` | 200 `Task` | One task. |
| `GET /tasks/{id}/audit` | 200 list of `AuditEvent` | What happened to one of your tasks, oldest first. |
| `GET /metrics` | 200 `Metrics` | Numbers about your own tasks. |
| `GET /me/counts` | 200 `MyCounts` | How many of your own tasks and files have each status, for the menu. |
| `GET /audit/events` | 200 `AuditEventPage` | Everyone's audit events, newest first. Auditors and admins only. |
| `GET /audit/export` | 200 CSV file | The same events and options as `/audit/events`, without paging. Auditors and admins only. |
| `GET /audit/verify` | 200 `AuditCheck` | Was any audit event changed, removed or moved? Option: `known_hash`. Auditors and admins only. |
| `GET /audit/overview` | 200 `AuditOverview` | Counts for the auditor dashboard. Needs `from`. Auditors and admins only. |
| `GET /audit/problems` | 200, list of `Problem` | What was stopped or failed, newest first. Needs `from`. Options: `kind` (`request`, `answer` or `task`), `limit`. Auditors and admins only. |
| `GET /admin/overview` | 200 `AdminOverview` | Counts and setup for the admin dashboard. Needs `from`. Admins only. |
| `GET /admin/people` | 200 `PersonPage` | Everyone with an account. Needs `from`: `tasks` counts from then on. Options: `cursor`, `limit`. Admins only. |
| `POST /admin/roles` | 204 | Give an email a role: `{"email": "...", "role": "auditor"}`. The role `user` takes other roles away. Admins only. |
| `POST /dev/login` | 200 | **Development only.** Test login for `alice`, `bob`, `auditor` or `admin`. Does not exist when `DEV_AUTH_ENABLED` is false. |

### Document

```json
{
  "id": "0b9f6c1e-58c3-4e7e-9d0b-0f3a0c0f9a11",
  "owner_id": "00000000-0000-4000-8000-000000000001",
  "filename": "scan.pdf",
  "content_type": "application/pdf",
  "size_bytes": 20480,
  "sha256": "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
  "status": "FAILED",
  "error": {"code": "NO_TEXT_IN_FILE", "message": "No readable text was found in this file. A scan or photo cannot be read. A scan or photo cannot be read.", "trace_id": "4c1f...", "retryable": false},
  "created_at": "2026-01-31T09:30:00Z"
}
```

| `status` | Meaning |
|---|---|
| `UNREAD` | Waiting, or being read right now. Ask again until it changes. A server that stopped, or a file from before this status existed, can leave a file like this. |
| `READY` | The AI can use it |
| `FAILED` | `error` says why, with the codes of a failed task (see below). If `retryable` is true, `POST /documents/{id}/read` can help. |

Deleting removes the file, its details and the pieces that the AI searches. Tasks about it stay, with
their answers, and their `document_id` becomes null. A task that still waits for a deleted file ends
with `FILE_DELETED`; it never uses other files instead.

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
| `FILE_BLOCKED` | P4's safety check found a password, or a card, Aadhaar or PAN number |
| `FILE_TOO_LONG` | More than a million characters of text |
| `FILE_MISSING` | The file is not on this server |
| `FILE_DELETED` | The person deleted the file before the AI was done with it |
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
| `search` | One complete id. Finds events of that person, task or file, or with that trace id. |
| `from`, `to` | Time range with a time zone. `from` is included, `to` is not. |
| `cursor`, `limit` | As for tasks (1 to 100, default 20) |

The API records `document.uploaded`, `document.processed`, `document.failed`, `document.deleted`,
`task.created`, `task.started`, `task.succeeded`, `task.failed`, `safety.input_passed`, `safety.input_blocked`,
`safety.output_blocked`, `safety.document_privacy_passed`, `safety.document_blocked` and
`role.changed` today. `actor_id` is null when the server did it by itself. Never put
secrets, request text, answers or file contents in `details`, because every auditor can read them.

Changes to a task, and reading or deleting a file, are saved in one database transaction with their
events, so neither exists without the other.

P4's code checks the text of a file before the AI gets it. `safety.document_privacy_passed` has the
`action` `allow` or `redact`: emails and phone numbers are replaced by a text such as
`[REDACTED_EMAIL]`. The uploaded file itself is not changed. `safety.document_blocked` lists the rules
that matched in `details.violations`.

A blocked request makes no task, only the event `safety.input_blocked`. The events of a blocked request
or answer list the rules that matched in `details.violations`. The person sees what kinds of text are
not allowed, but not which rule matched.

`role.changed` has `old_role`, `new_role` and the `user_id` in its details. The `user_id` is null if the
person has no account yet. The email is left out, because events can never be deleted.

Different from the handbook, to be agreed with P3: there is no `status` option because `AuditEvent`
has no status yet, and the handbook calls the upload event `document.ingested`.

`GET /audit/verify` checks the hash chain of the log. `problem` is null, or shows the first place that
is wrong:

```json
{
  "ok": false,
  "checked": 2,
  "unprotected": 0,
  "last_sequence": 2,
  "last_hash": "9f2c...",
  "problem": {"kind": "event_changed", "sequence": 3, "event_id": "0b9f6c1e-58c3-4e7e-9d0b-0f3a0c0f9a11"}
}
```

| `kind` | Meaning |
|---|---|
| `event_changed` | The data of this event is not what was saved |
| `event_missing` | The event with this number is gone |
| `link_broken` | The event before this one was replaced |
| `known_hash_missing` | The `known_hash` is not in the log: the newest events were removed, or all were replaced |

`unprotected` counts events from before the hash chain. Keep `last_hash` outside the database and send
it as `known_hash` the next time.

In the CSV export, a value that starts with `=`, `+`, `-` or `@` gets a `'` in front, so Excel does
not run it as a formula.

### Metrics

`tasks_by_status` always lists every status. `average_duration_seconds` is the time from created to
completed, and is null when no task has finished. `is_mock` is true when any counted task is a mock.

### Dashboards

`from` is a time with a time zone. The website sends the start of the day 6 days ago in the reader's
own time zone, so all dashboards show the same 7 days. The last one is today.

A stopped answer counts once: as the problem kind `answer`, not also as a failed task. In
`AuditOverview.failures` it is `OUTPUT_BLOCKED`.

A new role works from the person's next login. An old login keeps the old role for up to an hour,
but someone who is no longer an admin cannot change roles with it.

### Next page

If `next_cursor` is not null, send it back as `?cursor=...` to get the next page. Treat it as an
opaque value: do not build or change it yourself.

## Another web address

The website and the API normally share one address. If the website has its own, add it to
`WEBSITE_ORIGINS` (see README.md). Browsers then allow it to use `GET`, `POST` and `DELETE`, the
headers above, and to read `X-Trace-Id`.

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
| 404 | `FILE_MISSING` | The details of this file exist, but the file is not on this server |
| 405 | `METHOD_NOT_ALLOWED` | Wrong HTTP method |
| 409 | `IDEMPOTENCY_CONFLICT` | Key already used for different data |
| 409 | `OWN_ROLE` | Admins cannot change their own role |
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
| `GET /approvals` | P4 |
| `POST /approvals/{id}/decision` | P4 |

The `Approval` schema already exists in `backend/app/schemas`.

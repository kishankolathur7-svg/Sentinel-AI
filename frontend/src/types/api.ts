// These match the Pydantic contracts in backend/app/schemas. Change both together.

export type TaskStatus =
  | 'QUEUED'
  | 'RUNNING'
  | 'WAITING_APPROVAL'
  | 'CANCEL_REQUESTED'
  | 'SUCCEEDED'
  | 'FAILED'
  | 'CANCELLED'

export type Role = 'user' | 'auditor' | 'admin'

export interface ErrorDetail {
  code: string
  message: string
  trace_id: string
  retryable: boolean
}

/** How far the AI got with reading a file. */
export type DocumentStatus = 'UNREAD' | 'READY' | 'FAILED'

export interface Document {
  id: string
  owner_id: string
  filename: string
  content_type: 'text/csv' | 'application/pdf' | 'text/plain'
  size_bytes: number
  sha256: string
  status: DocumentStatus
  /** Why the file could not be read. */
  error: ErrorDetail | null
  created_at: string
}

export interface DocumentPage {
  items: Document[]
  next_cursor: string | null
}

export interface TaskCreate {
  request: string
  document_id: string | null
}

/** What `Task.result` holds when the AI answered from the person's files. */
export interface TaskAnswer {
  answer: string
  model: string
  sources: { document_id: string; filename: string; score: number }[]
}

export interface Task {
  id: string
  owner_id: string
  document_id: string | null
  request: string
  status: TaskStatus
  intent: string | null
  result: TaskAnswer | Record<string, unknown> | null
  error: ErrorDetail | null
  is_mock: boolean
  trace_id: string
  created_at: string
  updated_at: string
  completed_at: string | null
}

export interface TaskPage {
  items: Task[]
  next_cursor: string | null
}

export interface AuditEvent {
  id: string
  actor_id: string | null
  task_id: string | null
  document_id: string | null
  event_type: string
  details: Record<string, unknown>
  trace_id: string
  created_at: string
  previous_hash: string | null
  event_hash: string | null
}

export interface AuditEventPage {
  items: AuditEvent[]
  next_cursor: string | null
}

/** How many of your own tasks and files have each status. */
export interface MyCounts {
  tasks: Partial<Record<TaskStatus, number>>
  documents: Partial<Record<DocumentStatus, number>>
}

export interface MyWeek {
  /** Your own tasks on each of 7 days. The last one is today. */
  tasks_per_day: number[]
}

export interface AuditOverview {
  /** Grouped by the rules of the safety check that the requests broke. */
  blocked_requests: { rules: string[]; count: number }[]
  /** Requests that passed the first check, by how far they are now. */
  tasks: Partial<Record<TaskStatus, number>>
  /** Failed tasks by error code. OUTPUT_BLOCKED means that a safety check stopped the answer. */
  failures: Record<string, number>
}

export type ProblemKind = 'request' | 'answer' | 'task'

export interface Problem {
  id: string
  kind: ProblemKind
  created_at: string
  person: string | null
  rules: string[]
  /** Why a task failed. */
  code: string | null
  task_id: string | null
  trace_id: string
}

export interface Person {
  id: string
  email: string | null
  name: string | null
  role: Role
  is_you: boolean
  last_login_at: string | null
  /** How many tasks this person made since the start that was asked for. */
  tasks: number
}

export interface PersonPage {
  items: Person[]
  next_cursor: string | null
}

/** An email that was given a role, but the role does not work yet. */
export interface WaitingRole {
  email: string
  role: Role
  /** True: this person signed up, but did not confirm the email. */
  has_account: boolean
}

export interface AdminOverview {
  people: number
  logged_in_today: number
  /** The newest first. `name` is the email if someone has no name. */
  latest_logins: { id: string; name: string; last_login_at: string }[]
  /** Everyone's tasks on each of 7 days. */
  tasks_per_day: number[]
  documents: Partial<Record<DocumentStatus, number>>
  waiting: WaitingRole[]
  system: {
    storage: 'memory' | 'postgres'
    /** Null means the pretend AI. */
    ai_model: string | null
    dev_login_enabled: boolean
  }
}

/** Where people log in. The key is public. */
export interface AuthService {
  url: string
  public_key: string
}

export interface Health {
  status: 'ok'
  storage: 'memory' | 'postgres'
  auth: AuthService | null
}

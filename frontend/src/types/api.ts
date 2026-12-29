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

export interface Document {
  id: string
  owner_id: string
  filename: string
  content_type: 'text/csv' | 'application/pdf' | 'text/plain'
  size_bytes: number
  sha256: string
  created_at: string
}

export interface TaskCreate {
  request: string
  document_id: string | null
}

export interface Task {
  id: string
  owner_id: string
  document_id: string | null
  request: string
  status: TaskStatus
  intent: string | null
  result: Record<string, unknown> | null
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

/** Where people log in with Google or GitHub. The key is public. */
export interface AuthService {
  url: string
  public_key: string
}

export interface Health {
  status: 'ok'
  storage: 'memory' | 'postgres'
  dev_login_enabled: boolean
  auth: AuthService | null
}

export type DevUserName = 'alice' | 'bob' | 'auditor' | 'admin'

export interface DevLoginResponse {
  access_token: string
  username: DevUserName
  user_id: string
  role: Role
}

import type {
  AuditEventPage,
  DevLoginResponse,
  DevUserName,
  Document,
  ErrorDetail,
  Health,
  Task,
  TaskCreate,
  TaskPage,
  TaskStatus,
} from '../types/api'
import { getAccessToken, logOut } from './auth'
import { session } from './session'

const BASE = '/api/v1'

/** Every failed call throws this, so pages handle all failures the same way. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly traceId: string | null

  constructor(status: number, detail: Partial<ErrorDetail> & { code: string; message: string }) {
    super(detail.message)
    this.status = status
    this.code = detail.code
    this.traceId = detail.trace_id ?? null
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  let token: string | undefined
  try {
    token = await getAccessToken()
  } catch {
    throw new ApiError(0, {
      code: 'AUTH_UNAVAILABLE',
      message: 'The login service did not answer. Check your internet connection, then try again.',
    })
  }
  if (token) headers.set('Authorization', `Bearer ${token}`)

  let response: Response
  try {
    response = await fetch(BASE + path, { ...init, headers })
  } catch {
    throw unreachable(0)
  }

  // Not JSON means a proxy answered instead of the API, usually because the API is not running.
  const body = await response.json().catch(() => null)
  if (response.ok && body !== null) return body as T

  // Log out only if the token that failed is still the one in use.
  if (response.status === 401 && token && session.get()?.accessToken === token) {
    logOut('refused')
  }
  throw body?.error ? new ApiError(response.status, body.error) : unreachable(response.status)
}

function unreachable(status: number) {
  return new ApiError(status, {
    code: 'API_UNREACHABLE',
    message: 'The server did not answer. Check that the API is running, then try again.',
  })
}

function sendJson(body: unknown, headers: Record<string, string> = {}): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify(body),
  }
}

export const api = {
  getHealth: () => call<Health>('/health'),

  devLogin: (username: DevUserName) =>
    call<DevLoginResponse>('/dev/login', sendJson({ username })),

  uploadDocument(file: File) {
    const form = new FormData()
    form.append('file', file)
    return call<Document>('/documents', { method: 'POST', body: form })
  },

  getDocument: (id: string) => call<Document>(`/documents/${encodeURIComponent(id)}`),

  createTask: (task: TaskCreate, idempotencyKey: string) =>
    call<Task>('/tasks', sendJson(task, { 'Idempotency-Key': idempotencyKey })),

  listTasks(options: { status?: TaskStatus; cursor?: string } = {}) {
    const query = new URLSearchParams()
    if (options.status) query.set('status', options.status)
    if (options.cursor) query.set('cursor', options.cursor)
    return call<TaskPage>(`/tasks?${query}`)
  },

  getTask: (id: string) => call<Task>(`/tasks/${encodeURIComponent(id)}`),

  listAuditEvents(options: { type?: string; cursor?: string } = {}) {
    const query = new URLSearchParams()
    if (options.type) query.set('type', options.type)
    if (options.cursor) query.set('cursor', options.cursor)
    return call<AuditEventPage>(`/audit/events?${query}`)
  },
}

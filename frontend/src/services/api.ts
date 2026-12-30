import type {
  AdminOverview,
  AuditEventPage,
  AuditOverview,
  Document,
  DocumentPage,
  DocumentStatus,
  ErrorDetail,
  Health,
  MyCounts,
  MyWeek,
  PersonPage,
  Problem,
  ProblemKind,
  Role,
  Task,
  TaskCreate,
  TaskPage,
  TaskStatus,
} from '../types/api'
import { getAccessToken, logOut } from './auth'
import { session } from './session'

/** Usually empty, because the website and the API share one address. See README.md. */
const BASE = `${import.meta.env.VITE_API_URL ?? ''}/api/v1`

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

/** Sends the event "change" after something was added, changed or deleted on the server. */
export const changes = new EventTarget()

async function send(path: string, init: RequestInit = {}): Promise<Response> {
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

  if (response.ok) {
    if (init.method) changes.dispatchEvent(new Event('change'))
    return response
  }

  // Log out only if the token that failed is still the one in use.
  if (response.status === 401 && token && session.get()?.accessToken === token) {
    logOut('refused')
  }
  const body = await readJson(response)
  throw body?.error ? new ApiError(response.status, body.error) : unreachable(response.status)
}

/** Not JSON means a proxy answered instead of the API, usually because the API is not running. */
const readJson = (response: Response) => response.json().catch(() => null)

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await send(path, init)
  const body = await readJson(response)
  if (body === null) throw unreachable(response.status)
  return body as T
}

export interface AuditFilters {
  type?: string
  /** A complete id of a person, task or file, or a trace id. */
  search?: string
  /** Times with a time zone. `from` is included, `to` is not. */
  from?: string
  to?: string
}

/** Leaves out what is not set. */
function toQuery(options: object) {
  return new URLSearchParams(Object.entries(options).filter(([, value]) => value))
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

  getMyCounts: () => call<MyCounts>('/me/counts'),

  getMyWeek: (from: string) => call<MyWeek>(`/me/week?${toQuery({ from })}`),

  uploadDocument(file: File) {
    const form = new FormData()
    form.append('file', file)
    return call<Document>('/documents', { method: 'POST', body: form })
  },

  listDocuments: (options: { status?: DocumentStatus; cursor?: string; limit?: number } = {}) =>
    call<DocumentPage>(`/documents?${toQuery(options)}`),

  getDocument: (id: string) => call<Document>(`/documents/${encodeURIComponent(id)}`),

  async downloadDocument(id: string) {
    const response = await send(`/documents/${encodeURIComponent(id)}/file`)
    return response.blob()
  },

  readDocumentAgain: (id: string) =>
    call<Document>(`/documents/${encodeURIComponent(id)}/read`, { method: 'POST' }),

  async deleteDocument(id: string) {
    await send(`/documents/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },

  createTask: (task: TaskCreate, idempotencyKey: string) =>
    call<Task>('/tasks', sendJson(task, { 'Idempotency-Key': idempotencyKey })),

  listTasks: (options: { status?: TaskStatus; cursor?: string; limit?: number } = {}) =>
    call<TaskPage>(`/tasks?${toQuery(options)}`),

  getTask: (id: string) => call<Task>(`/tasks/${encodeURIComponent(id)}`),

  listAuditEvents: (options: AuditFilters & { cursor?: string } = {}) =>
    call<AuditEventPage>(`/audit/events?${toQuery(options)}`),

  getAuditOverview: (from: string) => call<AuditOverview>(`/audit/overview?${toQuery({ from })}`),

  listProblems: (options: { from: string; kind?: ProblemKind; limit?: number }) =>
    call<Problem[]>(`/audit/problems?${toQuery(options)}`),

  getAdminOverview: (from: string) => call<AdminOverview>(`/admin/overview?${toQuery({ from })}`),

  listPeople: (options: { from: string; cursor?: string }) =>
    call<PersonPage>(`/admin/people?${toQuery(options)}`),

  /** The role "user" takes other roles away. */
  async setRole(email: string, role: Role) {
    await send('/admin/roles', sendJson({ email, role }))
  },
}

import type { AuthService, Role } from '../types/api'

/** Who is logged in. Kept only until this browser tab closes. */
export interface Session {
  accessToken: string
  name: string
  role: Role
  /** Where the token is renewed. Only tests leave it out. */
  authService?: AuthService
}

/** Matches the check on GET /audit/events. The API decides; this only hides what would fail. */
export function canReadAuditLog(role: Role) {
  return role === 'auditor' || role === 'admin'
}

export const ROLES: Record<Role, string> = { user: 'User', auditor: 'Auditor', admin: 'Admin' }

const STORAGE_KEY = 'sentinel-session'
const listeners = new Set<() => void>()

function read(): Session | null {
  const saved = sessionStorage.getItem(STORAGE_KEY)
  if (!saved) return null
  try {
    return JSON.parse(saved) as Session
  } catch {
    return null
  }
}

let current = read()
let endedByServer = false

export const session = {
  get: () => current,

  /** True when the server refused the login, rather than the user logging out. */
  wasEndedByServer: () => endedByServer,

  set(next: Session | null, reason?: 'refused') {
    current = next
    endedByServer = reason === 'refused'
    if (next) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    else sessionStorage.removeItem(STORAGE_KEY)
    listeners.forEach((listener) => listener())
  },

  subscribe(listener: () => void) {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
}

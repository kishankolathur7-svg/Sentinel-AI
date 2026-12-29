import { AuthClient, isAuthRetryableFetchError, type Session as Login } from '@supabase/auth-js'
import type { AuthService, Role } from '../types/api'
import { session, type Session } from './session'

/** Login with Google and GitHub, through Supabase. The development login does not use this file. */
export type Provider = 'google' | 'github'

const PROVIDERS: Provider[] = ['google', 'github']
const ROLES: Role[] = ['user', 'auditor', 'admin']

let connected: { url: string; client: InstanceType<typeof AuthClient> } | null = null

function connect({ url, public_key }: AuthService) {
  if (connected?.url !== url) {
    const client = new AuthClient({
      url,
      headers: { apikey: public_key },
      flowType: 'pkce', // a stolen login code is useless in another browser
      storage: sessionStorage, // like our own session: gone when this tab closes
      storageKey: 'sentinel-auth',
      autoRefreshToken: false, // getAccessToken renews it when it is needed
      detectSessionInUrl: false, // prepareLogin does this, so the page can explain a failure
    })
    connected = { url, client }
  }
  return connected.client
}

/** The address of Google or GitHub's own login page. People come back to /login with a code. */
export async function getLoginAddress(service: AuthService, provider: Provider) {
  const { data, error } = await connect(service).signInWithOAuth({
    provider,
    options: { redirectTo: `${window.location.origin}/login`, skipBrowserRedirect: true },
  })
  if (error) throw error
  return data.url
}

export interface LoginOptions {
  /** The logins that are switched on in Supabase, or null when Supabase did not answer. */
  providers: Provider[] | null
  /** True when the code in the address could not be used to log in. */
  failed: boolean
}

export async function prepareLogin(
  service: AuthService,
  code: string | null,
): Promise<LoginOptions> {
  if (code && (await redeem(service, code))) return { providers: null, failed: false }
  return { providers: await getProviders(service), failed: code !== null }
}

// A code works only once, but React may ask twice.
let lastCode: { code: string; worked: Promise<boolean> } | null = null

function redeem(service: AuthService, code: string) {
  if (lastCode?.code !== code) lastCode = { code, worked: exchange(service, code) }
  return lastCode.worked
}

async function exchange(service: AuthService, code: string) {
  const { data } = await connect(service).exchangeCodeForSession(code)
  if (!data.session) return false
  session.set(toSession(service, data.session))
  return true
}

async function getProviders(service: AuthService) {
  try {
    const response = await fetch(`${service.url}/settings`, {
      headers: { apikey: service.public_key },
      signal: AbortSignal.timeout(5000),
    })
    const { external } = (await response.json()) as { external: Record<string, boolean> }
    return PROVIDERS.filter((provider) => external[provider])
  } catch {
    return null
  }
}

function toSession(service: AuthService, login: Login): Session {
  const { user, access_token } = login
  // Only a server can change app_metadata. People can edit user_metadata themselves, so it is
  // fine for a name but never for a role. The API checks the role again.
  const role = ROLES.find((known) => known === user.app_metadata.role) ?? 'user'
  const { full_name, user_name } = user.user_metadata
  const name = String(full_name || user_name || user.email || 'You')
  return { accessToken: access_token, name, role, authService: service }
}

/** The token for the API. A Supabase token lasts an hour, so an old one is renewed first. */
export async function getAccessToken(): Promise<string | undefined> {
  const user = session.get()
  if (!user?.authService) return user?.accessToken

  const { data, error } = await connect(user.authService).getSession()
  if (isAuthRetryableFetchError(error)) throw error

  // Someone logged out, or another request already renewed it, while we waited.
  if (session.get() !== user) return session.get()?.accessToken

  if (!data.session) {
    logOut('refused')
    return undefined
  }
  if (data.session.access_token !== user.accessToken) {
    session.set(toSession(user.authService, data.session))
  }
  return data.session.access_token
}

export function logOut(reason?: 'refused') {
  const service = session.get()?.authService
  session.set(null, reason)
  // Also ends the login at Supabase. If that fails, it is still removed from this browser.
  if (service) void connect(service).signOut({ scope: 'local' })
}

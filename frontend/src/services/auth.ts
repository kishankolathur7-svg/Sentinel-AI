import {
  AuthClient,
  isAuthRetryableFetchError,
  type AuthError,
  type Session as Login,
} from '@supabase/auth-js'
import type { AuthService, Role } from '../types/api'
import { session, type Session } from './session'

/** All logins go through Supabase: Google, GitHub, and email with a password. */
export type Provider = 'google' | 'github'
export type LoginMethod = Provider | 'email'

const METHODS: LoginMethod[] = ['google', 'github', 'email']
const ROLES: Role[] = ['user', 'auditor', 'admin']

/**
 * The login itself is gone when this tab closes, like our own session. Only the secret that belongs
 * to an email link is shared between tabs, because people open that link in a new tab.
 */
const storage = {
  getItem: (key: string) => storageFor(key).getItem(key),
  setItem: (key: string, value: string) => storageFor(key).setItem(key, value),
  removeItem: (key: string) => storageFor(key).removeItem(key),
}

function storageFor(key: string) {
  return key.endsWith('-code-verifier') ? localStorage : sessionStorage
}

let connected: { url: string; client: InstanceType<typeof AuthClient> } | null = null

function connect({ url, public_key }: AuthService) {
  if (connected?.url !== url) {
    const client = new AuthClient({
      url,
      headers: { apikey: public_key },
      flowType: 'pkce', // a stolen login code is useless in another browser
      storage,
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
  methods: LoginMethod[] | null
  /** True when the code in the address could not be used to log in. */
  failed: boolean
}

export async function prepareLogin(
  service: AuthService,
  code: string | null,
): Promise<LoginOptions> {
  const login = code && (await redeem(service, code))
  if (login) {
    session.set(toSession(service, login))
    return { methods: null, failed: false }
  }
  return { methods: await getMethods(service), failed: code !== null }
}

// A code works only once, but React may ask twice.
let lastCode: { code: string; login: Promise<Login | null> } | null = null

function redeem(service: AuthService, code: string) {
  if (lastCode?.code !== code) lastCode = { code, login: exchange(service, code) }
  return lastCode.login
}

async function exchange(service: AuthService, code: string) {
  const { data } = await connect(service).exchangeCodeForSession(code)
  return data.session
}

async function getMethods(service: AuthService) {
  try {
    const response = await fetch(`${service.url}/settings`, {
      headers: { apikey: service.public_key },
      signal: AbortSignal.timeout(5000),
    })
    const { external } = (await response.json()) as { external: Record<string, boolean> }
    return METHODS.filter((method) => external[method])
  } catch {
    return null
  }
}

/** A login step that Supabase refused, in words for the person. */
export class LoginError extends Error {
  readonly code: string | undefined

  constructor({ code, message }: { code?: string; message: string }) {
    super(message)
    this.code = code
  }
}

const REASONS: Record<string, string> = {
  invalid_credentials: 'The email or password is wrong.',
  email_not_confirmed: 'Confirm your email first. Open the link that we sent you.',
  email_address_invalid: 'This email address cannot be used. Check it for typing mistakes.',
  email_address_not_authorized:
    'We cannot send email to this address yet. Use Google or GitHub to log in.',
  over_email_send_rate_limit: 'Too many emails were sent. Wait an hour, then try again.',
  over_request_rate_limit: 'Too many tries. Wait a few minutes, then try again.',
  weak_password: 'This password is too easy to guess. Choose a longer one.',
  same_password: 'This is already your password. Choose a new one.',
  signup_disabled: 'New accounts cannot be made right now.',
  user_banned: 'This account is blocked. Ask an admin for help.',
}

function check(error: AuthError | null) {
  if (!error) return
  const { code } = error
  if (isAuthRetryableFetchError(error)) {
    throw new LoginError({
      message: 'The login service did not answer. Check your internet connection, then try again.',
    })
  }
  throw new LoginError({ code, message: REASONS[code ?? ''] ?? 'That did not work. Try again.' })
}

export const PASSWORD_LENGTH = 8

function checkNewPassword(password: string) {
  if (password.length >= PASSWORD_LENGTH) return
  throw new LoginError({
    code: 'weak_password',
    message: `Use at least ${PASSWORD_LENGTH} characters for your password.`,
  })
}

export async function logInWithEmail(service: AuthService, email: string, password: string) {
  const { data, error } = await connect(service).signInWithPassword({ email, password })
  check(error)
  if (data.session) session.set(toSession(service, data.session))
}

/** Where the link in the "confirm your email" message leads. */
const confirmedAddress = () => `${window.location.origin}/login?confirmed=yes`

/**
 * Makes an account. Returns true when the person has to confirm their email first. Supabase says the
 * same for an address that already has an account, so nobody can find out who uses Sentinel AI.
 */
export async function signUp(
  service: AuthService,
  { name, email, password }: { name: string; email: string; password: string },
) {
  checkNewPassword(password)
  const { data, error } = await connect(service).signUp({
    email,
    password,
    options: { data: { full_name: name }, emailRedirectTo: confirmedAddress() },
  })
  check(error)
  if (data.session) session.set(toSession(service, data.session))
  return data.session === null
}

export async function sendConfirmationAgain(service: AuthService, email: string) {
  const { error } = await connect(service).resend({
    type: 'signup',
    email,
    options: { emailRedirectTo: confirmedAddress() },
  })
  check(error)
}

export async function sendPasswordLink(service: AuthService, email: string) {
  const { error } = await connect(service).resetPasswordForEmail(email, {
    redirectTo: `${window.location.origin}/new-password`,
  })
  check(error)
}

/** True when this person may choose a new password: their link works, or they are logged in. */
export async function canSetPassword(service: AuthService, code: string | null) {
  if (code) return (await redeem(service, code)) !== null
  const { data } = await connect(service).getSession()
  return data.session !== null
}

/** Saves the new password and logs the person in. */
export async function setPassword(service: AuthService, password: string) {
  checkNewPassword(password)
  const client = connect(service)
  const { error } = await client.updateUser({ password })
  check(error)
  const { data } = await client.getSession()
  if (data.session) session.set(toSession(service, data.session))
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

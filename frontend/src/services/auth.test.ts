import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api } from './api'
import { getAccessToken, getLoginAddress, logOut, prepareLogin } from './auth'
import { session } from './session'

// These tests use the real Supabase library. Only the network is made up.
const service = { url: 'https://auth.test', public_key: 'sb_publishable_test' }
const HOUR = 3600

let answers: Record<string, () => Response>
let requests: { path: string; headers: Headers; body: string }[]

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status })
}

function part(value: unknown) {
  return btoa(JSON.stringify(value)).replace(/=/g, '')
}

function login(name: string, expiresIn = HOUR, metadata: object = {}) {
  const expires_at = Math.floor(Date.now() / 1000) + expiresIn
  const user = {
    id: 'u1',
    email: 'priya@example.com',
    app_metadata: metadata,
    user_metadata: { full_name: 'Priya', role: 'admin' },
  }
  return {
    access_token: `${part({ alg: 'ES256' })}.${part({ exp: expires_at, name })}.c2ln`,
    refresh_token: `refresh-${name}`,
    token_type: 'bearer',
    expires_in: expiresIn,
    expires_at,
    user,
  }
}

async function comeBackFromGitHub(result = login('first')) {
  answers['/token?grant_type=pkce'] = () => json(result)
  await getLoginAddress(service, 'github')
  return prepareLogin(service, `code-${Math.random()}`)
}

beforeEach(() => {
  requests = []
  answers = {
    '/settings': () => json({ external: { google: false, github: true, email: true } }),
    '/logout?scope=local': () => new Response(null, { status: 204 }),
    '/api/v1/tasks?': () => json({ items: [], next_cursor: null }),
  }
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const path = String(input).replace(service.url, '')
    requests.push({ path, headers: new Headers(init?.headers), body: String(init?.body) })
    if (!answers[path]) throw new TypeError(`offline: ${path}`)
    return answers[path]()
  })
})

afterEach(async () => {
  logOut()
  await vi.waitFor(() => expect(sessionStorage.getItem('sentinel-auth')).toBeNull())
  sessionStorage.clear()
})

test('the GitHub button leads to Supabase, which sends people back to our login page', async () => {
  const address = new URL(await getLoginAddress(service, 'github'))
  expect(address.origin + address.pathname).toBe('https://auth.test/authorize')
  expect(address.searchParams.get('provider')).toBe('github')
  expect(address.searchParams.get('redirect_to')).toContain(`${window.location.origin}/login`)
  expect(address.searchParams.get('code_challenge')).toBeTruthy()
})

test('only offers the logins that are switched on in Supabase', async () => {
  expect(await prepareLogin(service, null)).toEqual({ providers: ['github'], failed: false })
})

test('says so when Supabase cannot be reached', async () => {
  delete answers['/settings']
  expect(await prepareLogin(service, null)).toEqual({ providers: null, failed: false })
})

test('coming back from GitHub logs the person in', async () => {
  await comeBackFromGitHub()
  expect(session.get()).toMatchObject({ name: 'Priya', accessToken: login('first').access_token })
})

test('nobody can make themselves an admin through their own profile', async () => {
  await comeBackFromGitHub()
  expect(session.get()?.role).toBe('user')
})

test('the role that you set in Supabase is used', async () => {
  await comeBackFromGitHub(login('first', HOUR, { role: 'auditor' }))
  expect(session.get()?.role).toBe('auditor')
})

test('a code works once, even when React asks twice', async () => {
  answers['/token?grant_type=pkce'] = () => json(login('first'))
  await getLoginAddress(service, 'github')
  const [one, two] = await Promise.all([
    prepareLogin(service, 'same-code'),
    prepareLogin(service, 'same-code'),
  ])
  expect([one.failed, two.failed]).toEqual([false, false])
  expect(requests.filter((request) => request.path.startsWith('/token'))).toHaveLength(1)
})

test('a code that did not start in this browser is refused', async () => {
  answers['/token?grant_type=pkce'] = () => json(login('stranger'))
  expect((await prepareLogin(service, 'code-from-a-stranger')).failed).toBe(true)
  expect(session.get()).toBeNull()
})

test('an old login is renewed before the API is asked', async () => {
  await comeBackFromGitHub(login('first', 5))
  const renewed = login('second')
  answers['/token?grant_type=refresh_token'] = () => json(renewed)
  await api.listTasks()
  const request = requests.find((sent) => sent.path === '/api/v1/tasks?')
  expect(request?.headers.get('Authorization')).toBe(`Bearer ${renewed.access_token}`)
  expect(session.get()?.accessToken).toBe(renewed.access_token)
})

test('a login that Supabase no longer accepts ends', async () => {
  await comeBackFromGitHub(login('first', -5))
  answers['/token?grant_type=refresh_token'] = () =>
    json({ code: 'refresh_token_not_found', message: 'Invalid Refresh Token' }, 400)
  expect(await getAccessToken()).toBeUndefined()
  expect(session.get()).toBeNull()
  expect(session.wasEndedByServer()).toBe(true)
})

test('log out also tells Supabase, and nothing stays in the browser', async () => {
  await comeBackFromGitHub()
  logOut()
  expect(session.get()).toBeNull()
  expect(session.wasEndedByServer()).toBe(false)
  await vi.waitFor(() =>
    expect(requests.map((request) => request.path)).toContain('/logout?scope=local'),
  )
  expect(sessionStorage.getItem('sentinel-auth')).toBeNull()
})

test('the development login needs no Supabase', async () => {
  session.set({ accessToken: 'dev', name: 'Alice', role: 'user' })
  expect(await getAccessToken()).toBe('dev')
  expect(requests).toEqual([])
})

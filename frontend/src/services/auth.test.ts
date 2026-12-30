import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api } from './api'
import {
  canSetPassword,
  disconnect,
  finishConnecting,
  getAccount,
  getConnectAddress,
  getAccessToken,
  getLoginAddress,
  logInWithEmail,
  logOut,
  logOutEverywhere,
  prepareLogin,
  saveName,
  sendConfirmationAgain,
  sendPasswordLink,
  setPassword,
  signUp,
} from './auth'
import { session } from './session'

// These tests use the real Supabase library. Only the network is made up.
const service = { url: 'https://auth.test', public_key: 'sb_publishable_test' }
const HOUR = 3600
// One start time for all tests. Two logins made a second apart would have different tokens.
const STARTED = Math.floor(Date.now() / 1000)

let answers: Record<string, () => Response>
let requests: { path: string; headers: Headers; body: string }[]

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status })
}

function part(value: unknown) {
  return btoa(JSON.stringify(value)).replace(/=/g, '')
}

function login(name: string, expiresIn = HOUR, metadata: object = {}) {
  const expires_at = STARTED + expiresIn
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
  localStorage.clear()
})

test('the GitHub button leads to Supabase, which sends people back to our login page', async () => {
  const address = new URL(await getLoginAddress(service, 'github'))
  expect(address.origin + address.pathname).toBe('https://auth.test/authorize')
  expect(address.searchParams.get('provider')).toBe('github')
  expect(address.searchParams.get('redirect_to')).toContain(`${window.location.origin}/login`)
  expect(address.searchParams.get('code_challenge')).toBeTruthy()
})

test('only offers the logins that are switched on in Supabase', async () => {
  expect(await prepareLogin(service, null)).toEqual({ methods: ['github', 'email'], failed: false })
})

test('says so when Supabase cannot be reached', async () => {
  delete answers['/settings']
  expect(await prepareLogin(service, null)).toEqual({ methods: null, failed: false })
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

const person = { name: 'Priya', email: 'priya@example.com', password: 'a long password' }

function bodyOf(request?: { body: string }) {
  return request && request.body !== 'undefined' ? request.body : '{}'
}

function sent(path: string) {
  const request = requests.find((one) => one.path.startsWith(path))
  const address = new URL(request?.path ?? '', service.url)
  return { body: JSON.parse(bodyOf(request)), goesTo: address.searchParams.get('redirect_to') }
}

function refuse(code: string) {
  const body = JSON.stringify({ code, message: 'Words from Supabase' })
  const headers = { 'X-Supabase-Api-Version': '2024-01-01' }
  return () => new Response(body, { status: 400, headers })
}

/** Supabase adds the address to return to, so match the start of the path. */
function answer(path: string, response: () => Response) {
  const back = path === '/recover' ? '/new-password' : '/login?confirmed=yes'
  answers[`${path}?redirect_to=${encodeURIComponent(window.location.origin + back)}`] = response
}

test('email and password log the person in', async () => {
  const result = login('mail')
  answers['/token?grant_type=password'] = () => json(result)
  await logInWithEmail(service, person.email, person.password)
  expect(session.get()).toMatchObject({ name: 'Priya', accessToken: result.access_token })
})

test.each([
  ['invalid_credentials', 'The email or password is wrong.'],
  ['something_new', 'That did not work. Try again.'],
])('a refused login (%s) is explained in our own words', async (code, message) => {
  answers['/token?grant_type=password'] = refuse(code)
  await expect(logInWithEmail(service, person.email, 'wrong')).rejects.toMatchObject({
    code,
    message,
  })
  expect(session.get()).toBeNull()
})

test('says so when Supabase does not answer', async () => {
  await expect(logInWithEmail(service, person.email, person.password)).rejects.toThrow(
    'did not answer',
  )
})

test('a new account waits until the email is confirmed', async () => {
  answer('/signup', () => json({ id: 'u1', email: person.email, app_metadata: {} }))
  expect(await signUp(service, person)).toBe(true)
  expect(session.get()).toBeNull()
  expect(sent('/signup').body).toMatchObject({ data: { full_name: 'Priya' } })
  expect(sent('/signup').goesTo).toBe(`${window.location.origin}/login?confirmed=yes`)
})

test('without email confirmation a new account is logged in at once', async () => {
  answer('/signup', () => json(login('new')))
  expect(await signUp(service, person)).toBe(false)
  expect(session.get()?.name).toBe('Priya')
})

test('the confirmation can be sent again', async () => {
  answer('/resend', () => json({}))
  await sendConfirmationAgain(service, person.email)
  expect(sent('/resend').body).toMatchObject({ type: 'signup', email: person.email })
})

test('a password link works in a new tab, and logs in only after the new password', async () => {
  answer('/recover', () => json({}))
  await sendPasswordLink(service, person.email)
  sessionStorage.clear() // a new tab starts with an empty one

  answers['/token?grant_type=pkce'] = () => json(login('link'))
  expect(await canSetPassword(service, 'code-from-email')).toBe(true)
  expect(session.get()).toBeNull()

  answers['/user'] = () => json(login('link').user)
  await setPassword(service, 'another long password')
  expect(sent('/user').body).toMatchObject({ password: 'another long password' })
  expect(session.get()?.name).toBe('Priya')
})

const google = {
  id: 'g',
  identity_id: 'identity-google',
  user_id: 'u1',
  provider: 'google',
  identity_data: { email: 'priya@gmail.test' },
}
const github = { ...google, identity_id: 'identity-github', provider: 'github' }

test('the profile shows how someone can log in', async () => {
  await comeBackFromGitHub()
  const user = { ...login('first').user, created_at: '2026-12-29T10:00:00Z' }
  answers['/user'] = () => json({ ...user, identities: [google] })
  expect(await getAccount(service)).toMatchObject({
    name: 'Priya',
    email: 'priya@example.com',
    hasPassword: false,
    canDisconnect: false,
    connections: { google: { account: 'priya@gmail.test' } },
  })

  github.identity_data = { ...google.identity_data, user_name: 'priya-codes' } as never
  user.user_metadata = { ...user.user_metadata, has_password: true } as never
  answers['/user'] = () => json({ ...user, identities: [google, github] })
  expect(await getAccount(service)).toMatchObject({
    hasPassword: true,
    canDisconnect: true,
    connections: { github: { account: 'priya-codes' } },
  })
})

test('a chosen name wins over the name from Google', async () => {
  await comeBackFromGitHub()
  const { user } = login('first')
  answers['/user'] = () =>
    json({ ...user, user_metadata: { full_name: 'Priya', display_name: 'Pri' } })
  await saveName(service, 'Pri')
  expect(sent('/user').body).toMatchObject({ data: { display_name: 'Pri' } })
  expect(session.get()?.name).toBe('Pri')
})

test('connecting GitHub leads to GitHub and back to the profile', async () => {
  await comeBackFromGitHub()
  const real = answers
  answers = new Proxy(real, {
    get: (all, path: string) =>
      path.startsWith('/user/identities/authorize')
        ? () => json({ url: 'https://github.test/allow' })
        : all[path],
  })
  expect(await getConnectAddress(service, 'github')).toBe('https://github.test/allow')
  const asked = sent('/user/identities/authorize')
  expect(asked.goesTo).toBe(`${window.location.origin}/profile?connected=github`)

  answers['/token?grant_type=pkce'] = () => json(login('connected'))
  expect(await finishConnecting(service, 'code-connect')).toBe(true)
  expect(session.get()?.accessToken).toBe(login('connected').access_token)
})

test('says so when connecting is not switched on in Supabase', async () => {
  await comeBackFromGitHub()
  answers = new Proxy(answers, {
    get: (all, path: string) =>
      path.startsWith('/user/identities/authorize') ? refuse('manual_linking_disabled') : all[path],
  })
  await expect(getConnectAddress(service, 'github')).rejects.toThrow('not switched on')
})

test('disconnecting removes only that account', async () => {
  await comeBackFromGitHub()
  answers['/user/identities/identity-github'] = () => json({})
  await disconnect(service, { account: 'priya', identity: github })
  expect(requests.map((request) => request.path)).toContain('/user/identities/identity-github')
  expect(session.get()).not.toBeNull()
})

test('logging out on all devices needs an answer from Supabase', async () => {
  await comeBackFromGitHub()
  await expect(logOutEverywhere(service)).rejects.toThrow('did not answer')
  expect(session.get()).not.toBeNull()

  answers['/logout?scope=global'] = () => new Response(null, { status: 204 })
  await logOutEverywhere(service)
  expect(session.get()).toBeNull()
})

test('without a link or a login, nobody can set a password', async () => {
  expect(await canSetPassword(service, null)).toBe(false)
  expect(await canSetPassword(service, 'code-from-another-browser')).toBe(false)
})

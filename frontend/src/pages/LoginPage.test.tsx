import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'
import * as auth from '../services/auth'
import { session } from '../services/session'
import type { Health, Role } from '../types/api'

const FIRST_PAGES: [Role, string][] = [
  ['user', 'Your dashboard'],
  ['auditor', 'Auditor dashboard'],
  ['admin', 'Admin dashboard'],
]

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.spyOn(api, 'listTasks').mockResolvedValue({ items: [], next_cursor: null })
  vi.spyOn(api, 'listAuditEvents').mockResolvedValue({ items: [], next_cursor: null })
})
afterEach(() => session.set(null))

const service = { url: 'https://auth.test', public_key: 'sb_publishable_test' }

function serverHas(auth: Health['auth']) {
  vi.spyOn(api, 'getHealth').mockResolvedValue({ status: 'ok', storage: 'memory', auth })
}

function supabaseHas(...methods: auth.LoginMethod[]) {
  serverHas(service)
  vi.spyOn(auth, 'prepareLogin').mockResolvedValue({ methods, failed: false })
}

test.each(FIRST_PAGES)('after login, a %s starts on %s', async (role, title) => {
  supabaseHas('email')
  const logIn = vi.spyOn(auth, 'logInWithEmail').mockImplementation(async () => {
    session.set({ accessToken: 'token', name: 'Priya', role })
  })
  open('/login')
  await userEvent.type(await screen.findByLabelText('Email'), 'priya@example.com')
  await userEvent.type(screen.getByLabelText('Password'), 'a long password')
  await userEvent.click(screen.getByRole('button', { name: 'Log in with email' }))
  expect(await screen.findByRole('heading', { level: 1, name: title })).toBeVisible()
  expect(logIn).toHaveBeenCalledWith(service, 'priya@example.com', 'a long password')
})

test('there is no login without an account', async () => {
  supabaseHas('google', 'github', 'email')
  open('/login')
  expect(await screen.findByRole('button', { name: 'Continue with Google' })).toBeVisible()
  expect(screen.queryByText(/development/i)).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Log in as')).not.toBeInTheDocument()
})

test('says so when login is not set up', async () => {
  serverHas(null)
  open('/login')
  expect(await screen.findByRole('alert')).toHaveTextContent('not set up')
})

test('only shows logins that are switched on', async () => {
  supabaseHas('github')
  vi.spyOn(auth, 'getLoginAddress').mockResolvedValue('#to-github')
  open('/login')
  await userEvent.click(await screen.findByRole('button', { name: 'Continue with GitHub' }))
  expect(auth.getLoginAddress).toHaveBeenCalledWith(service, 'github')
  expect(window.location.hash).toBe('#to-github')
  expect(screen.queryByRole('button', { name: 'Continue with Google' })).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Email')).not.toBeInTheDocument()
})

test('someone who did not confirm their email can get the link again', async () => {
  supabaseHas('email')
  vi.spyOn(auth, 'logInWithEmail').mockRejectedValue(
    new auth.LoginError({ code: 'email_not_confirmed', message: 'Confirm your email first.' }),
  )
  const again = vi.spyOn(auth, 'sendConfirmationAgain').mockResolvedValue()
  open('/login')
  await userEvent.type(await screen.findByLabelText('Email'), 'priya@example.com')
  await userEvent.type(screen.getByLabelText('Password'), 'a long password{Enter}')
  expect(await screen.findByRole('alert')).toHaveTextContent('Confirm your email first.')
  await userEvent.click(screen.getByRole('button', { name: 'Send the link again' }))
  expect(await screen.findByRole('status')).toHaveTextContent('a new link is on its way')
  expect(again).toHaveBeenCalledWith(service, 'priya@example.com')
})

test('a link that was opened in another browser still confirms the email', async () => {
  serverHas(service)
  vi.spyOn(auth, 'prepareLogin').mockResolvedValue({ methods: ['email'], failed: true })
  open('/login?confirmed=yes&code=abc')
  expect(await screen.findByText('Your email is confirmed. You can log in now.')).toBeVisible()
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
})

test('coming back from GitHub opens your first page', async () => {
  serverHas(service)
  vi.spyOn(auth, 'prepareLogin').mockImplementation(async (_, code) => {
    await new Promise((done) => setTimeout(done, 50))
    session.set({ accessToken: `token for ${code}`, name: 'Priya', role: 'user' })
    return { methods: ['github'], failed: false }
  })
  open('/login?code=abc')
  expect(await screen.findByText('Logging you in…')).toBeVisible()
  expect(await screen.findByRole('heading', { level: 1, name: 'Your dashboard' })).toBeVisible()
  expect(session.get()?.accessToken).toBe('token for abc')
})

test.each([
  ['?error=access_denied&error_description=Call+this+number', false, /cancelled/],
  ['?error=server_error&error_description=Call+this+number', false, /did not work/],
  ['?confirmed=yes&error=access_denied&error_code=otp_expired', false, /too old/],
  ['?code=old', true, /did not work/],
])('explains a login that failed: %s', async (query, failed, message) => {
  serverHas(service)
  vi.spyOn(auth, 'prepareLogin').mockResolvedValue({ methods: ['github'], failed })
  open(`/login${query}`)
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(screen.queryByText(/Call this number/)).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Continue with GitHub' })).toBeEnabled()
})

test.each(FIRST_PAGES)('the home address takes a %s to %s', async (role, title) => {
  session.set({ accessToken: 'token', name: 'Test', role })
  open('/')
  expect(await screen.findByRole('heading', { level: 1, name: title })).toBeVisible()
})

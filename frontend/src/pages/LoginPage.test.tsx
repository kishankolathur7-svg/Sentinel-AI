import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'
import * as auth from '../services/auth'
import { session } from '../services/session'
import type { DevUserName, Health, Role } from '../types/api'

const FIRST_PAGES: [DevUserName, Role, string][] = [
  ['alice', 'user', 'Your tasks'],
  ['auditor', 'auditor', 'Audit log'],
  ['admin', 'admin', 'Audit log'],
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

test.each(FIRST_PAGES)('after login, %s (%s) starts on %s', async (username, role, title) => {
  serverHas(null)
  vi.spyOn(api, 'devLogin').mockResolvedValue({
    access_token: 'token',
    username,
    user_id: 'id',
    role,
  })
  open('/login')
  await userEvent.selectOptions(await screen.findByLabelText('Log in as'), username)
  await userEvent.click(screen.getByRole('button', { name: 'Log in' }))
  expect(await screen.findByRole('heading', { level: 1, name: title })).toBeVisible()
})

function serverHas(auth: Health['auth']) {
  vi.spyOn(api, 'getHealth').mockResolvedValue({
    status: 'ok',
    storage: 'memory',
    dev_login_enabled: true,
    auth,
  })
}

const service = { url: 'https://auth.test', public_key: 'sb_publishable_test' }

test('without Supabase, only the development login can be used', async () => {
  serverHas(null)
  open('/login')
  expect(await screen.findByLabelText('Log in as')).toBeEnabled()
  for (const name of ['Continue with Google', 'Continue with GitHub', 'Log in with email']) {
    expect(screen.getByRole('button', { name })).toBeDisabled()
  }
})

test('only logins that are switched on can be used', async () => {
  serverHas(service)
  vi.spyOn(auth, 'prepareLogin').mockResolvedValue({ providers: ['github'], failed: false })
  vi.spyOn(auth, 'getLoginAddress').mockResolvedValue('#to-github')
  open('/login')
  const github = await screen.findByRole('button', { name: 'Continue with GitHub' })
  expect(github).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeDisabled()
  expect(screen.getByText('Google and email login are not connected yet.')).toBeVisible()

  await userEvent.click(github)
  expect(auth.getLoginAddress).toHaveBeenCalledWith(service, 'github')
  expect(window.location.hash).toBe('#to-github')
})

test('coming back from GitHub opens your first page', async () => {
  serverHas(service)
  vi.spyOn(auth, 'prepareLogin').mockImplementation(async (_, code) => {
    session.set({ accessToken: `token for ${code}`, name: 'Priya', role: 'user' })
    return { providers: ['github'], failed: false }
  })
  open('/login?code=abc')
  expect(screen.getByRole('status')).toHaveTextContent('Logging you in')
  expect(await screen.findByRole('heading', { level: 1, name: 'Your tasks' })).toBeVisible()
  expect(session.get()?.accessToken).toBe('token for abc')
})

test.each([
  ['?error=access_denied&error_description=Call+this+number', false, /cancelled/],
  ['?error=server_error&error_description=Call+this+number', false, /did not work/],
  ['?code=old', true, /did not work/],
])('explains a login that failed: %s', async (query, failed, message) => {
  serverHas(service)
  vi.spyOn(auth, 'prepareLogin').mockResolvedValue({ providers: ['github'], failed })
  open(`/login${query}`)
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(screen.queryByText(/Call this number/)).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Continue with GitHub' })).toBeEnabled()
})

test.each(FIRST_PAGES)('the home address takes %s (%s) to %s', async (_, role, title) => {
  session.set({ accessToken: 'token', name: 'Test', role })
  open('/')
  expect(await screen.findByRole('heading', { level: 1, name: title })).toBeVisible()
})

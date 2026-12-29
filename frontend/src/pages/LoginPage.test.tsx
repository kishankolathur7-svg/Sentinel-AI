import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'
import { session } from '../services/session'
import type { DevUserName, Role } from '../types/api'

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
  vi.spyOn(api, 'getHealth').mockResolvedValue({
    status: 'ok',
    storage: 'memory',
    dev_login_enabled: true,
  })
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

test('login methods that are not connected yet cannot be used', () => {
  vi.spyOn(api, 'getHealth').mockResolvedValue({
    status: 'ok',
    storage: 'memory',
    dev_login_enabled: true,
  })
  open('/login')
  for (const name of ['Continue with Google', 'Continue with GitHub', 'Log in with email']) {
    expect(screen.getByRole('button', { name })).toBeDisabled()
  }
  expect(screen.getByText(/not connected yet/i)).toBeVisible()
})

test.each(FIRST_PAGES)('the home address takes %s (%s) to %s', async (_, role, title) => {
  session.set({ accessToken: 'token', name: 'Test', role })
  open('/')
  expect(await screen.findByRole('heading', { level: 1, name: title })).toBeVisible()
})

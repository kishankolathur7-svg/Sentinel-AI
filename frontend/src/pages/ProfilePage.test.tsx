import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'
import * as auth from '../services/auth'
import { session } from '../services/session'

const service = { url: 'https://auth.test', public_key: 'sb_publishable_test' }
const google = { account: 'priya@gmail.test', identity: {} as never }
const github = { account: 'priya-codes', identity: {} as never }
const account: auth.Account = {
  name: 'Priya',
  email: 'priya@example.com',
  joinedAt: '2026-12-29T10:00:00Z',
  lastLoginAt: '2026-12-29T10:02:00Z',
  hasPassword: true,
  connections: { google },
  canDisconnect: true,
}

function open(path = '/profile') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

function accountIs(changes: Partial<auth.Account> = {}) {
  return vi.spyOn(auth, 'getAccount').mockResolvedValue({ ...account, ...changes })
}

beforeEach(() => {
  session.set({ accessToken: 'token', name: 'Priya', role: 'user' })
  vi.spyOn(api, 'getHealth').mockResolvedValue({ status: 'ok', storage: 'memory', auth: service })
  vi.spyOn(api, 'listTasks').mockResolvedValue({ items: [], next_cursor: null })
})
afterEach(() => session.set(null))

test('your name in the menu opens the profile, where you log out', async () => {
  accountIs()
  open('/tasks')
  expect(screen.queryByRole('button', { name: 'Log out' })).not.toBeInTheDocument()
  await userEvent.click(screen.getByRole('link', { name: 'Priya, your profile' }))
  expect(await screen.findByLabelText('Email')).toHaveValue('priya@example.com')
  expect(within(screen.getByRole('main')).getByText('User')).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: 'Log out' }))
  expect(session.get()).toBeNull()
})

test('saves a new name without the spaces around it', async () => {
  accountIs()
  const save = vi.spyOn(auth, 'saveName').mockResolvedValue()
  open()
  const field = await screen.findByLabelText('Name')
  await userEvent.clear(field)
  await userEvent.type(field, ' Pri ')
  await userEvent.click(screen.getByRole('button', { name: 'Save name' }))
  expect(await screen.findByText('Saved')).toBeVisible()
  expect(save).toHaveBeenCalledWith(service, 'Pri')
})

test('Connect leads to GitHub', async () => {
  accountIs()
  const connect = vi.spyOn(auth, 'getConnectAddress').mockResolvedValue('#allow-github')
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Connect GitHub' }))
  await vi.waitFor(() => expect(window.location.hash).toBe('#allow-github'))
  expect(connect).toHaveBeenCalledWith(service, 'github')
})

test('explains why connecting is refused', async () => {
  accountIs()
  vi.spyOn(auth, 'getConnectAddress').mockRejectedValue(new Error('Not switched on yet.'))
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Connect GitHub' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Not switched on yet.')
})

test('coming back from GitHub finishes connecting', async () => {
  accountIs({ connections: { google, github } })
  const finish = vi.spyOn(auth, 'finishConnecting').mockResolvedValue(true)
  open('/profile?connected=github&code=abc')
  expect(await screen.findByText(/GitHub is connected/)).toBeVisible()
  expect(finish.mock.calls).toEqual([[service, 'abc']])
})

test('says so when coming back did not work', async () => {
  accountIs()
  vi.spyOn(auth, 'finishConnecting').mockResolvedValue(false)
  open('/profile?connected=github&code=old')
  expect(await screen.findByRole('alert')).toHaveTextContent('Connecting did not work')
})

test('an account of someone else cannot be connected', async () => {
  accountIs()
  open('/profile?connected=github&error=server_error&error_code=identity_already_exists')
  expect(await screen.findByRole('alert')).toHaveTextContent('belongs to another')
})

test('Disconnect removes one way to log in', async () => {
  const load = accountIs({ connections: { google, github } })
  const remove = vi.spyOn(auth, 'disconnect').mockResolvedValue()
  open()
  const button = await screen.findByRole('button', { name: 'Disconnect GitHub' })
  load.mockResolvedValue(account)
  await userEvent.click(button)
  expect(await screen.findByRole('button', { name: 'Connect GitHub' })).toBeVisible()
  expect(screen.getByText('GitHub is disconnected.')).toBeVisible()
  expect(remove).toHaveBeenCalledWith(service, github)
})

test('the only account cannot be disconnected', async () => {
  accountIs({ canDisconnect: false, hasPassword: false })
  open()
  expect(await screen.findByText(/first connect another account/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Disconnect Google' })).not.toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Set a password' })).toHaveAttribute(
    'href',
    '/new-password',
  )
})

test('logging out on all devices also ends this login', async () => {
  accountIs()
  const out = vi
    .spyOn(auth, 'logOutEverywhere')
    .mockImplementation(async () => session.set(null))
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Log out on all devices' }))
  expect(out).toHaveBeenCalledWith(service)
  expect(session.get()).toBeNull()
})

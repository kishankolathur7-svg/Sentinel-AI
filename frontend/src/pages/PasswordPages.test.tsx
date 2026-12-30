import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'
import * as auth from '../services/auth'
import { session } from '../services/session'

const service = { url: 'https://auth.test', public_key: 'sb_publishable_test' }
const priya = { accessToken: 'token', name: 'Priya', role: 'user' } as const

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  vi.spyOn(api, 'getHealth').mockResolvedValue({ status: 'ok', storage: 'memory', auth: service })
  vi.spyOn(api, 'listTasks').mockResolvedValue({ items: [], next_cursor: null })
})
afterEach(() => session.set(null))

async function fillSignUp(password: string) {
  open('/signup')
  await userEvent.type(await screen.findByLabelText('Your name'), 'Priya')
  await userEvent.type(screen.getByLabelText('Email'), 'priya@example.com')
  await userEvent.type(screen.getByLabelText('New password'), password)
  await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
}

test('a new account asks you to check your email', async () => {
  const signUp = vi.spyOn(auth, 'signUp').mockResolvedValue(true)
  await fillSignUp('a long password')
  expect(await screen.findByRole('heading', { level: 1, name: 'Check your email' })).toBeVisible()
  expect(screen.getByText('priya@example.com')).toBeVisible()
  expect(signUp).toHaveBeenCalledWith(service, {
    name: 'Priya',
    email: 'priya@example.com',
    password: 'a long password',
  })
})

test('someone who already has an account can get a password link instead', async () => {
  vi.spyOn(auth, 'signUp').mockResolvedValue(true)
  const send = vi.spyOn(auth, 'sendPasswordLink').mockResolvedValue()
  await fillSignUp('a long password')
  expect(await screen.findByText(/no link was sent/)).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: 'Send me a password link' }))
  expect(await screen.findByRole('status')).toHaveTextContent('password link for priya@example.com')
  expect(send).toHaveBeenCalledWith(service, 'priya@example.com')
})

test('a short password is not sent', async () => {
  const send = vi.spyOn(globalThis, 'fetch')
  await fillSignUp('short')
  expect(await screen.findByRole('alert')).toHaveTextContent('Use at least 8 characters')
  expect(send).not.toHaveBeenCalled()
})

test('a refused account keeps what you typed', async () => {
  vi.spyOn(auth, 'signUp').mockRejectedValue(new Error('Too many emails were sent.'))
  await fillSignUp('a long password')
  expect(await screen.findByRole('alert')).toHaveTextContent('Too many emails were sent.')
  expect(screen.getByLabelText('Your name')).toHaveValue('Priya')
})

test('the password can be shown', async () => {
  open('/signup')
  const field = await screen.findByLabelText('New password')
  expect(field).toHaveAttribute('type', 'password')
  await userEvent.click(screen.getByRole('button', { name: 'Show password' }))
  expect(field).toHaveAttribute('type', 'text')
})

test('forgot password never says whether an account exists', async () => {
  const send = vi.spyOn(auth, 'sendPasswordLink').mockResolvedValue()
  open('/forgot-password')
  await userEvent.type(await screen.findByLabelText('Email'), 'priya@example.com{Enter}')
  expect(await screen.findByText(/has an account/)).toHaveTextContent('If priya@example.com has')
  expect(send).toHaveBeenCalledWith(service, 'priya@example.com')
})

test('a password link lets you choose a new password and logs you in', async () => {
  const canSet = vi.spyOn(auth, 'canSetPassword').mockResolvedValue(true)
  const save = vi.spyOn(auth, 'setPassword').mockImplementation(async () => session.set(priya))
  open('/new-password?code=abc')
  await userEvent.type(await screen.findByLabelText('New password'), 'another password')
  // The code leaves the address, because it works only once.
  expect(canSet.mock.calls).toEqual([
    [service, 'abc'],
    [service, null],
  ])
  await userEvent.click(screen.getByRole('button', { name: 'Save and log in' }))
  expect(await screen.findByRole('heading', { level: 1, name: 'Your dashboard' })).toBeVisible()
  expect(save).toHaveBeenCalledWith(service, 'another password')
})

test('an old password link offers a new one', async () => {
  vi.spyOn(auth, 'canSetPassword').mockResolvedValue(false)
  open('/new-password?error=access_denied&error_code=otp_expired')
  expect(await screen.findByRole('alert')).toHaveTextContent('This link does not work.')
  expect(screen.getByRole('link', { name: 'Get a new link' })).toHaveAttribute(
    'href',
    '/forgot-password',
  )
})

test('people who are logged in do not see the sign up page', async () => {
  session.set(priya)
  open('/signup')
  expect(await screen.findByRole('heading', { level: 1, name: 'Your dashboard' })).toBeVisible()
})

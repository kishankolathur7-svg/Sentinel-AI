import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi, type MockInstance } from 'vitest'
import { App } from '../App'
import { api, ApiError } from '../services/api'
import { session } from '../services/session'
import type { AdminOverview, AuditOverview, Person, Problem, Role } from '../types/api'

const OVERVIEW: AdminOverview = {
  people: 2,
  tasks_per_day: [0, 4, 0, 0, 0, 0, 2],
  documents: { READY: 5, FAILED: 1 },
  waiting: [],
  system: { storage: 'postgres', ai_model: null, dev_login_enabled: false },
}
const PRIYA: Person = {
  id: '1',
  email: 'priya@example.com',
  name: 'Priya',
  role: 'admin',
  is_you: true,
  last_login_at: new Date().toISOString(),
  tasks: 7,
}
const BOB: Person = {
  ...PRIYA,
  id: '2',
  email: 'Bob@example.com',
  name: 'Bob',
  role: 'user',
  is_you: false,
  last_login_at: null,
}
const AUDIT: AuditOverview = {
  blocked_requests: [
    { rules: ['aadhaar', 'credit_card'], count: 2 },
    { rules: ['phone_number'], count: 1 },
    { rules: ['safety_bypass'], count: 2 },
  ],
  tasks: { SUCCEEDED: 38, FAILED: 5, RUNNING: 1 },
  failures: { OUTPUT_BLOCKED: 2, AI_UNAVAILABLE: 3 },
}
const PROBLEM: Problem = {
  id: 'p1',
  kind: 'request',
  created_at: new Date().toISOString(),
  person: 'Bob',
  rules: ['credit_card'],
  code: null,
  task_id: null,
  trace_id: 'trace-1',
}

let getAdmin: MockInstance<typeof api.getAdminOverview>
let listPeople: MockInstance<typeof api.listPeople>
let setRole: MockInstance<typeof api.setRole>
let getAudit: MockInstance<typeof api.getAuditOverview>
let listProblems: MockInstance<typeof api.listProblems>

beforeEach(() => {
  getAdmin = vi.spyOn(api, 'getAdminOverview').mockResolvedValue(OVERVIEW)
  listPeople = vi.spyOn(api, 'listPeople').mockResolvedValue({ items: [PRIYA, BOB], next_cursor: null })
  setRole = vi.spyOn(api, 'setRole').mockResolvedValue()
  getAudit = vi.spyOn(api, 'getAuditOverview').mockResolvedValue(AUDIT)
  listProblems = vi.spyOn(api, 'listProblems').mockResolvedValue([PROBLEM])
})
afterEach(() => session.set(null))

function openAs(role: Role, path = '/') {
  session.set({ accessToken: 'token', name: 'Test', role })
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

test('normal users have no dashboard', async () => {
  vi.spyOn(api, 'listTasks').mockResolvedValue({ items: [], next_cursor: null })
  openAs('user', '/dashboard')
  expect(await screen.findByRole('heading', { name: 'Your tasks' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'Dashboard' })).toBeNull()
  expect(getAdmin).not.toHaveBeenCalled()
  expect(getAudit).not.toHaveBeenCalled()
})

test('admins start on their own dashboard', async () => {
  openAs('admin')
  expect(screen.getByRole('heading', { name: 'Admin dashboard' })).toBeVisible()
  expect(await screen.findByRole('heading', { name: '2 people' })).toBeVisible()
  expect(
    screen.getByRole('heading', { name: '1 thing to do before real people use it' }),
  ).toBeVisible()
  expect(screen.getByText('Not connected. Answers are pretend.').closest('li')).toHaveClass('to-do')
  expect(screen.getByText('Connected').closest('li')).not.toHaveClass('to-do')
  expect(screen.getByRole('heading', { name: '6 tasks in the last 7 days' })).toBeVisible()
  const days = within(screen.getByRole('list', { name: 'Tasks each day' })).getAllByRole('listitem')
  expect(days).toHaveLength(7)
  expect(days[6]).toHaveTextContent('2Today')
  expect(screen.getByRole('heading', { name: '6 files' })).toBeVisible()
  expect(screen.getByText('Could not be read').closest('li')).toHaveTextContent('1')
  expect(getAudit).not.toHaveBeenCalled()
})

test('says when everything is set up', async () => {
  getAdmin.mockResolvedValue({ ...OVERVIEW, system: { ...OVERVIEW.system, ai_model: 'qwen3:4b' } })
  openAs('admin')
  expect(
    await screen.findByRole('heading', { name: 'Everything is ready for real people' }),
  ).toBeVisible()
})

test('a role is only saved after a second click', async () => {
  openAs('admin')
  const role = await screen.findByLabelText('Role of Bob')
  await userEvent.selectOptions(role, 'Admin')
  expect(setRole).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: /^Cancel/ }))
  expect(role).toHaveValue('user')

  await userEvent.selectOptions(role, 'Auditor')
  await userEvent.click(screen.getByRole('button', { name: 'Save: Bob becomes an auditor' }))
  expect(setRole).toHaveBeenCalledExactlyOnceWith('Bob@example.com', 'auditor')
  expect(await screen.findByText('Saved. Bob is an auditor from the next login.')).toBeVisible()
  expect(role).toHaveValue('auditor')
  expect(screen.queryByRole('button', { name: /^Save/ })).toBeNull()
})

test('a role that could not be saved is not shown as saved', async () => {
  setRole.mockRejectedValue(new ApiError(403, { code: 'FORBIDDEN', message: 'Not an admin.' }))
  openAs('admin')
  await userEvent.selectOptions(await screen.findByLabelText('Role of Bob'), 'Auditor')
  await userEvent.click(screen.getByRole('button', { name: /^Save/ }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Not an admin.')
  expect(screen.queryByText(/^Saved/)).toBeNull()
})

test('you cannot change your own role', async () => {
  openAs('admin')
  expect(await screen.findByText('Admin (you)')).toBeVisible()
  expect(screen.queryByLabelText('Role of Priya')).toBeNull()
})

test('gives a role to an email without an account, and removes it again', async () => {
  openAs('admin')
  await userEvent.type(await screen.findByLabelText('Email'), 'new@example.com')
  await userEvent.selectOptions(screen.getByLabelText('Role'), 'Admin')
  getAdmin.mockResolvedValue({
    ...OVERVIEW,
    waiting: [{ email: 'new@example.com', role: 'admin', has_account: false }],
  })
  await userEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(setRole).toHaveBeenLastCalledWith('new@example.com', 'admin')
  expect(await screen.findByText('Admin, no account yet')).toBeVisible()
  expect(screen.getByLabelText('Email')).toHaveValue('')

  getAdmin.mockResolvedValue(OVERVIEW)
  await userEvent.click(screen.getByRole('button', { name: 'Remove the role of new@example.com' }))
  expect(setRole).toHaveBeenLastCalledWith('new@example.com', 'user')
  await waitFor(() => expect(screen.queryByText('Admin, no account yet')).toBeNull())
})

test('a role that waits for a confirmed email is not shown as active', async () => {
  openAs('admin')
  const role = await screen.findByLabelText('Role of Bob')
  getAdmin.mockResolvedValue({
    ...OVERVIEW,
    waiting: [{ email: 'bob@example.com', role: 'auditor', has_account: true }],
  })
  await userEvent.selectOptions(role, 'Auditor')
  await userEvent.click(screen.getByRole('button', { name: /^Save/ }))
  expect(await screen.findByText('Auditor, email not confirmed yet')).toBeVisible()
  expect(role).toHaveValue('user')
})

test('adds more people below the first ones', async () => {
  listPeople.mockResolvedValueOnce({ items: [PRIYA], next_cursor: 'next' })
  listPeople.mockResolvedValueOnce({ items: [BOB], next_cursor: null })
  openAs('admin')
  await userEvent.click(await screen.findByRole('button', { name: 'Show more people' }))
  expect(await screen.findByText('Bob')).toBeVisible()
  expect(screen.getByText('Priya')).toBeVisible()
  const [first, second] = listPeople.mock.calls
  expect(second[0]).toEqual({ from: first[0].from, cursor: 'next' })
})

test('a failed dashboard can be loaded again', async () => {
  getAdmin.mockRejectedValueOnce(new ApiError(500, { code: 'X', message: 'It broke.' }))
  openAs('admin')
  expect(await screen.findByText('It broke.')).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('Priya')).toBeVisible()
})

test('auditors see where requests stopped, but no accounts', async () => {
  openAs('auditor')
  expect(screen.getByRole('heading', { name: 'Auditor dashboard' })).toBeVisible()
  const flow = await screen.findByRole('region', {
    name: 'The last 7 days: 49 requests, 10 did not get through',
  })
  const stops = within(flow).getAllByRole('listitem')
  expect(stops.map((stop) => stop.textContent)).toEqual([
    '49Requests sent',
    '44Passed the first check5 stopped before the AI saw them',
    '40Answered by the AI3 failed, 1 not finished yet',
    '38Shown to the person2 answers stopped',
  ])
  const why = within(screen.getByRole('region', { name: 'Why' })).getAllByRole('listitem')
  expect(why.map((reason) => reason.textContent)).toEqual([
    'Private details in a request3',
    'The AI did not answer3',
    'Text that tells the AI to ignore its rules2',
    'The answer did not pass the safety check2',
  ])
  expect(getAdmin).not.toHaveBeenCalled()
  expect(listPeople).not.toHaveBeenCalled()
})

test('explains each kind of problem', async () => {
  listProblems.mockResolvedValue([
    PROBLEM,
    { ...PROBLEM, id: 'p2', person: null, rules: ['instruction_override'] },
    { ...PROBLEM, id: 'p3', kind: 'answer', rules: ['email', 'phone_number'] },
    { ...PROBLEM, id: 'p4', kind: 'task', rules: [], code: 'AI_UNAVAILABLE' },
    { ...PROBLEM, id: 'p5', kind: 'task', rules: [], code: 'NEW_CODE', person: null },
  ])
  openAs('auditor')
  for (const text of [
    'Bob wrote a card number.',
    'Someone told the AI to ignore its rules.',
    'It had an email address and a phone number in it. Bob did not see it.',
    'The AI did not answer. Asked by Bob.',
    'Unknown reason (NEW_CODE).',
  ]) {
    expect(await screen.findByText(text)).toBeVisible()
  }
})

test('shows one kind of problem, and says when there is none', async () => {
  openAs('auditor')
  await screen.findByText('Bob wrote a card number.')
  listProblems.mockResolvedValue([])
  await userEvent.selectOptions(screen.getByLabelText('Show'), 'Failed tasks')
  expect(await screen.findByText('No problems')).toBeVisible()
  expect(listProblems.mock.lastCall?.[0]).toMatchObject({ kind: 'task', limit: 6 })
})

test('a problem opens in the audit log', async () => {
  const listEvents = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValue({ items: [], next_cursor: null })
  openAs('auditor')
  await userEvent.click(await screen.findByRole('link', { name: 'See what happened' }))
  expect(await screen.findByLabelText('Find an id')).toHaveValue('trace-1')
  expect(listEvents).toHaveBeenLastCalledWith({ search: 'trace-1' })
})

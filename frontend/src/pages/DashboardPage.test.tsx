import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi, type MockInstance } from 'vitest'
import { App } from '../App'
import { api, ApiError } from '../services/api'
import { session } from '../services/session'
import type {
  AdminOverview,
  AuditOverview,
  Document,
  MyCounts,
  Person,
  Problem,
  Role,
  Task,
} from '../types/api'

const OVERVIEW: AdminOverview = {
  people: 2,
  logged_in_today: 1,
  latest_logins: [{ id: '1', name: 'Priya', last_login_at: new Date().toISOString() }],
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

const itemsIn = (card: string) =>
  within(screen.getByRole('region', { name: card }))
    .getAllByRole('listitem')
    .map((item) => item.textContent)

const numbers = () =>
  within(screen.getByRole('list', { name: 'The most important numbers' }))
    .getAllByRole('listitem')
    .map((item) => item.textContent)

const TASK: Task = {
  id: 't1',
  owner_id: 'me',
  document_id: null,
  request: 'Which clients pay late?',
  status: 'SUCCEEDED',
  intent: null,
  result: { answer: 'None', model: 'm', sources: [{ document_id: 'd', filename: 'a', score: 1 }] },
  error: null,
  is_mock: false,
  trace_id: 'trace',
  created_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
  completed_at: null,
}
const FAILED_TASK: Task = {
  ...TASK,
  id: 't2',
  request: 'Open the payroll file',
  status: 'FAILED',
  result: null,
  error: { code: 'OUTPUT_BLOCKED', message: 'Stopped.', trace_id: 't', retryable: false },
}
const WAITING: Task = {
  ...TASK,
  id: 't3',
  request: 'Email the total',
  status: 'WAITING_APPROVAL',
  result: null,
}
const BAD_FILE: Document = {
  id: 'd1',
  owner_id: 'me',
  filename: 'scan.pdf',
  content_type: 'application/pdf',
  size_bytes: 1,
  sha256: '',
  status: 'FAILED',
  error: { code: 'FILE_BLOCKED', message: 'Stopped.', trace_id: 't', retryable: false },
  created_at: new Date().toISOString(),
}

function mockMine(counts: MyCounts, tasks: Task[], waiting: Task[] = [], files: Document[] = []) {
  vi.spyOn(api, 'getMyWeek').mockResolvedValue({ tasks_per_day: [1, 3, 2, 0, 1, 4, 3] })
  vi.spyOn(api, 'listTasks').mockImplementation(({ status } = {}) =>
    Promise.resolve({ items: status ? waiting : tasks, next_cursor: null }),
  )
  vi.spyOn(api, 'listDocuments').mockResolvedValue({ items: files, next_cursor: null })
  return vi.spyOn(api, 'getMyCounts').mockResolvedValue(counts)
}

test('users see what needs them and what the AI did', async () => {
  mockMine(
    { tasks: { WAITING_APPROVAL: 1, SUCCEEDED: 9, FAILED: 1 }, documents: { READY: 5, FAILED: 4 } },
    [WAITING, TASK, FAILED_TASK],
    [WAITING],
    [BAD_FILE],
  )
  openAs('user')
  await screen.findByRole('heading', { name: 'To do' })
  expect(numbers()).toEqual([
    '5To doLook at these first',
    '0RunningThe AI has nothing to do',
    '14Tasks in 7 days3 of them today',
    '9Files5 the AI can use',
  ])
  expect(itemsIn('To do')).toEqual([
    'Email the totalThe AI needs your yes or no.Decide',
    'The AI cannot use scan.pdfThe file has a password or a private number in it.See the file',
  ])
  expect(screen.getByText('And 3 more.')).toBeVisible()
  const latest = itemsIn('Latest tasks')
  expect(latest[0]).toMatch(/Email the totalWaiting for youDecide$/)
  expect(latest[1]).toMatch(/Which clients pay late\?Finished, 1 file usedRead the answer$/)
  expect(latest[2]).toMatch(/Open the payroll fileStopped by a safety checkSee why$/)
  for (const link of screen.getAllByRole('link', { name: 'Decide: Email the total' })) {
    expect(link).toHaveAttribute('href', '/tasks/t3')
  }
  expect(getAdmin).not.toHaveBeenCalled()
  expect(getAudit).not.toHaveBeenCalled()
})

test('a new user sees where to start', async () => {
  mockMine({ tasks: {}, documents: {} }, [])
  openAs('user')
  expect(await screen.findByText('Nothing needs you right now.')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Create your first task' })).toBeVisible()
  expect(numbers()[0]).toBe('0To doNothing needs you')
})

test('the dashboard changes by itself while the AI works', async () => {
  vi.useFakeTimers()
  try {
    mockMine({ tasks: { RUNNING: 1 }, documents: {} }, [{ ...TASK, status: 'RUNNING' }])
    openAs('user')
    await act(() => vi.advanceTimersByTimeAsync(0))
    expect(numbers()[1]).toBe('1RunningThe AI is working')
    mockMine({ tasks: { SUCCEEDED: 1 }, documents: {} }, [TASK])
    await act(() => vi.advanceTimersByTimeAsync(5_000))
    expect(numbers()[1]).toBe('0RunningThe AI has nothing to do')
    const calls = vi.mocked(api.getMyWeek).mock.calls.length
    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(api.getMyWeek).toHaveBeenCalledTimes(calls)
  } finally {
    vi.useRealTimers()
  }
})

test('admins start on their own dashboard', async () => {
  openAs('admin')
  expect(screen.getByRole('heading', { name: 'Admin dashboard' })).toBeVisible()
  expect(await screen.findByRole('heading', { name: 'People' })).toBeVisible()
  expect(numbers()).toEqual([
    '1To doBefore real people use it',
    '2People1 logged in today',
    '6Tasks in 7 days2 of them today',
    '6Files1 could not be read',
  ])
  expect(itemsIn('To do')).toEqual(['Connect a real AIAnswers are pretend until then.'])
  expect(itemsIn('Last logins')[0]).toMatch(/^PPriyaToday/)
  const days = within(screen.getByRole('list', { name: 'Tasks each day' })).getAllByRole('listitem')
  expect(days).toHaveLength(7)
  expect(days[6]).toHaveTextContent('2Today')
  expect(itemsIn('Files')).toEqual(['Ready5', 'Not readable1'])
  expect(getAudit).not.toHaveBeenCalled()
})

test('says when everything is set up', async () => {
  getAdmin.mockResolvedValue({ ...OVERVIEW, system: { ...OVERVIEW.system, ai_model: 'qwen3:4b' } })
  openAs('admin')
  expect(await screen.findByText('Everything is ready for real people.')).toBeVisible()
  expect(numbers()[0]).toBe('0To doReady for real people')
})

test('lists everything that is not set up', async () => {
  getAdmin.mockResolvedValue({
    ...OVERVIEW,
    system: { storage: 'memory', ai_model: null, dev_login_enabled: true },
  })
  openAs('admin')
  await screen.findByRole('heading', { name: 'To do' })
  expect(itemsIn('To do')).toEqual([
    'Connect the databaseEverything is lost after a restart.',
    'Connect a real AIAnswers are pretend until then.',
    'Switch off the test loginsAnyone could log in with them.',
  ])
})

test('the button on top jumps to the form for a role', async () => {
  openAs('admin')
  const field = await screen.findByLabelText('Email')
  await userEvent.click(screen.getByRole('button', { name: 'Give someone a role' }))
  expect(field).toHaveFocus()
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
  expect(screen.getByText('Admin (you)')).toBeVisible()
  const [first, second] = listPeople.mock.calls
  expect(second[0]).toEqual({ from: first[0].from, cursor: 'next' })
})

test('a failed dashboard can be loaded again', async () => {
  getAdmin.mockRejectedValueOnce(new ApiError(500, { code: 'X', message: 'It broke.' }))
  openAs('admin')
  expect(await screen.findByText('It broke.')).toBeVisible()
  await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('Admin (you)')).toBeVisible()
})

test('auditors see where requests stopped, but no accounts', async () => {
  openAs('auditor')
  expect(screen.getByRole('heading', { name: 'Auditor dashboard' })).toBeVisible()
  await screen.findByRole('heading', { name: 'Why 10 did not get through' })
  expect(numbers()).toEqual([
    '49Requests in 7 daysFrom everyone',
    '38Answers shownThey passed every check',
    '7Stopped5 requests, 2 answers',
    '3FailedThe AI could not finish',
  ])
  expect(itemsIn('How requests ended')).toEqual([
    'Shown38',
    'Stopped7',
    'Failed3',
    'No answer yet1',
  ])
  expect(itemsIn('Why 10 did not get through')).toEqual([
    'Private details in a request3',
    'The AI did not answer3',
    'Text that tells the AI to ignore its rules2',
    'The answer did not pass the safety check2',
  ])
  expect(getAdmin).not.toHaveBeenCalled()
  expect(listPeople).not.toHaveBeenCalled()
})

test('says when nothing was stopped', async () => {
  getAudit.mockResolvedValue({ blocked_requests: [], tasks: {}, failures: {} })
  openAs('auditor')
  expect(await screen.findByRole('heading', { name: 'Everything got through' })).toBeVisible()
  expect(screen.getByText('Nobody asked anything in the last 7 days.')).toBeVisible()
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
  expect(await screen.findByText('Nothing like this happened in the last 7 days.')).toBeVisible()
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

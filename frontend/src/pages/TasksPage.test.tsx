import { act, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api, ApiError } from '../services/api'
import { session } from '../services/session'
import type { Task, TaskStatus } from '../types/api'

function makeTask(id: string, status: TaskStatus, changes: Partial<Task> = {}): Task {
  return {
    id,
    owner_id: 'me',
    document_id: null,
    request: `Request ${id}`,
    status,
    intent: null,
    result: null,
    error: null,
    is_mock: false,
    trace_id: 't',
    created_at: '2026-01-31T09:30:00Z',
    updated_at: '2026-01-31T09:30:00Z',
    completed_at: null,
    ...changes,
  }
}

/** Answers like the API: every task, or only those with the status that was asked for. */
function serverHas(tasks: Task[]) {
  vi.spyOn(api, 'listTasks').mockImplementation(async ({ status } = {}) => ({
    items: tasks.filter((task) => !status || task.status === status),
    next_cursor: null,
  }))
}

function open(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

beforeEach(() => session.set({ accessToken: 'token', name: 'Alice', role: 'user' }))
afterEach(() => session.set(null))

test('a task that waits for a person is shown first, with a link to it', async () => {
  serverHas([makeTask('1', 'QUEUED'), makeTask('2', 'WAITING_APPROVAL')])
  open('/tasks')
  const panel = await screen.findByRole('region', { name: 'One task is waiting for you' })
  expect(panel).toHaveTextContent('Request 2')
  expect(within(panel).getByRole('link')).toHaveAttribute('href', '/tasks/2')
})

test('counts the tasks when more than one is waiting', async () => {
  serverHas([makeTask('1', 'WAITING_APPROVAL'), makeTask('2', 'WAITING_APPROVAL')])
  open('/tasks')
  expect(await screen.findByText('2 tasks are waiting for you')).toBeVisible()
})

test('nothing is said about waiting when no task waits', async () => {
  serverHas([makeTask('1', 'QUEUED')])
  open('/tasks')
  expect(await screen.findByRole('link', { name: 'Request 1' })).toBeVisible()
  expect(screen.queryByText(/waiting for you$/, { selector: 'h2' })).toBeNull()
})

test.each([
  ['/tasks', 'Tasks'],
  ['/tasks/7', 'Tasks'],
  ['/tasks/new', 'New task'],
])('at %s the menu marks only %s', async (path, name) => {
  serverHas([])
  vi.spyOn(api, 'getTask').mockResolvedValue(makeTask('7', 'QUEUED'))
  open(path)
  const menu = screen.getByRole('navigation', { name: 'Main' })
  const current = within(menu)
    .getAllByRole('link')
    .filter((link) => link.getAttribute('aria-current') === 'page')
  expect(current.map((link) => link.textContent)).toEqual([name])
  expect(await screen.findByRole('heading', { level: 1 })).toBeVisible()
})

test('a task page has the request as its heading', async () => {
  vi.spyOn(api, 'getTask').mockResolvedValue(makeTask('7', 'RUNNING'))
  open('/tasks/7')
  expect(await screen.findByRole('heading', { level: 1, name: 'Request 7' })).toBeVisible()
})

test('a long request is cut in the heading and complete below it', async () => {
  const request = 'word '.repeat(100).trim()
  vi.spyOn(api, 'getTask').mockResolvedValue(makeTask('7', 'RUNNING', { request }))
  open('/tasks/7')
  expect(await screen.findByText(request)).toBeVisible()
  expect(screen.getByRole('heading', { level: 1 }).textContent?.length).toBeLessThan(100)
})

test('a waiting task says honestly that decisions cannot be made here yet', async () => {
  vi.spyOn(api, 'getTask').mockResolvedValue(makeTask('7', 'WAITING_APPROVAL'))
  open('/tasks/7')
  expect(await screen.findByRole('heading', { name: 'This task needs a decision' })).toBeVisible()
  expect(screen.queryByRole('button', { name: /approve/i })).toBeNull()
})

test.each([
  ['RUNNING', null, 'The AI is working on it.'],
  ['WAITING_APPROVAL', null, 'No result yet.'],
  ['CANCELLED', '2026-01-31T10:00:00Z', 'No result.'],
] as const)('without a result, a %s task says so', async (status, completed_at, text) => {
  vi.spyOn(api, 'getTask').mockResolvedValue(makeTask('7', status, { completed_at }))
  open('/tasks/7')
  expect(await screen.findByText(text)).toBeVisible()
})

const ANSWER = {
  answer: 'Sales were highest in May.',
  model: 'm',
  sources: [{ document_id: 'd', filename: 'sales.csv', score: 0.9 }],
}

test('a running task shows its answer by itself, with the file it came from', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    const now = new Date().toISOString()
    const done = makeTask('7', 'SUCCEEDED', { result: ANSWER, completed_at: now })
    const getTask = vi
      .spyOn(api, 'getTask')
      .mockResolvedValueOnce(makeTask('7', 'QUEUED', { created_at: now }))
      .mockResolvedValueOnce(makeTask('7', 'RUNNING', { created_at: now }))
      .mockResolvedValue(done)
    open('/tasks/7')
    expect(await screen.findByText('The AI is working on it.')).toBeVisible()
    await act(() => vi.advanceTimersByTimeAsync(2_100))
    expect(getTask).toHaveBeenCalledTimes(2)
    await act(() => vi.advanceTimersByTimeAsync(2_100))
    expect(await screen.findByText(ANSWER.answer)).toBeVisible()
    expect(screen.getByText('sales.csv')).toBeVisible()
    expect(screen.queryByText(/pretend answer/)).toBeNull()

    await act(() => vi.advanceTimersByTimeAsync(60_000))
    expect(getTask).toHaveBeenCalledTimes(3) // it stops asking when the task is done
  } finally {
    vi.useRealTimers()
  }
})

test('a pretend answer says that it is one', async () => {
  const task = makeTask('7', 'SUCCEEDED', { result: ANSWER, is_mock: true })
  vi.spyOn(api, 'getTask').mockResolvedValue(task)
  open('/tasks/7')
  expect(await screen.findByText(/pretend answer/)).toBeVisible()
})

test('a failed task says why, and offers a new one', async () => {
  const error = {
    code: 'NO_TEXT_IN_FILE',
    message: 'No text was found in this file.',
    trace_id: 't',
    retryable: false,
  }
  vi.spyOn(api, 'getTask').mockResolvedValue(
    makeTask('7', 'FAILED', { error, completed_at: '2026-01-31T10:00:00Z' }),
  )
  open('/tasks/7')
  expect(await screen.findByText(error.message)).toBeVisible()
  expect(screen.getByRole('link', { name: 'Start a new task' })).toBeVisible()
})

test('a task that cannot be loaded shows the reason', async () => {
  vi.spyOn(api, 'getTask').mockRejectedValue(
    new ApiError(404, { code: 'NOT_FOUND', message: 'Task not found' }),
  )
  open('/tasks/7')
  expect(await screen.findByRole('alert')).toHaveTextContent('Task not found')
})

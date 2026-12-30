import { act, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'
import { session } from '../services/session'
import type { MyCounts, Role } from '../types/api'

const NOTHING: MyCounts = { tasks: {}, documents: {} }

beforeEach(() => {
  vi.spyOn(api, 'listTasks').mockResolvedValue({ items: [], next_cursor: null })
})
afterEach(() => {
  vi.useRealTimers()
  session.set(null)
})

function openAs(role: Role, path = '/analytics') {
  session.set({ accessToken: 'token', name: 'Priya', role })
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

const stopsIn = (group: string) =>
  within(screen.getByRole('list', { name: group }))
    .getAllByRole('link')
    .map((link) => link.textContent?.trim())

test('users see only their own work', () => {
  vi.spyOn(api, 'getMyCounts').mockResolvedValue(NOTHING)
  openAs('user')
  expect(stopsIn('Your work')).toEqual(['Tasks', 'Files', 'Analytics'])
  expect(screen.queryByRole('list', { name: 'Check the website' })).toBeNull()
  expect(screen.getByRole('link', { name: 'New task' })).toHaveAttribute('href', '/tasks/new')
})

test.each(['auditor', 'admin'] as const)('%ss have two groups', (role) => {
  vi.spyOn(api, 'getMyCounts').mockResolvedValue(NOTHING)
  openAs(role)
  expect(stopsIn('Check the website')).toEqual(['Dashboard', 'Audit log'])
  expect(stopsIn('Your work')).toEqual(['Tasks', 'Files'])
})

test('says what is going on, and is red only when the person has to act', async () => {
  vi.spyOn(api, 'getMyCounts').mockResolvedValue({
    tasks: { QUEUED: 1, RUNNING: 1, SUCCEEDED: 9 },
    documents: { READY: 3, FAILED: 1 },
  })
  openAs('user')
  const tasks = await screen.findByRole('link', { name: 'Tasks 2 running' })
  const files = screen.getByRole('link', { name: 'Files 1 could not be read' })
  expect(tasks.querySelector('.act')).toBeNull()
  expect(files.querySelector('.act')).not.toBeNull()
})

test('a task that waits for the person is more important than running ones', async () => {
  vi.spyOn(api, 'getMyCounts').mockResolvedValue({
    tasks: { RUNNING: 4, WAITING_APPROVAL: 1 },
    documents: {},
  })
  openAs('user')
  const tasks = await screen.findByRole('link', { name: 'Tasks 1 waiting for you' })
  expect(tasks.querySelector('.act')).not.toBeNull()
})

test('looks again while a task runs, and stops when it is done', async () => {
  vi.useFakeTimers()
  const count = vi
    .spyOn(api, 'getMyCounts')
    .mockResolvedValueOnce({ tasks: { RUNNING: 1 }, documents: {} })
    .mockResolvedValue({ tasks: { SUCCEEDED: 1 }, documents: {} })
  openAs('user')
  await act(() => vi.advanceTimersByTimeAsync(0))
  expect(screen.getByRole('link', { name: 'Tasks 1 running' })).toBeVisible()
  await act(() => vi.advanceTimersByTimeAsync(5_000))
  expect(screen.getByRole('link', { name: 'Tasks' })).toBeVisible()
  await act(() => vi.advanceTimersByTimeAsync(60_000))
  expect(count).toHaveBeenCalledTimes(2)
})

test('looks again after something was changed on the server', async () => {
  const count = vi
    .spyOn(api, 'getMyCounts')
    .mockResolvedValueOnce({ tasks: {}, documents: { FAILED: 1 } })
    .mockResolvedValue(NOTHING)
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(null, { status: 204 }))
  openAs('user')
  expect(await screen.findByRole('link', { name: 'Files 1 could not be read' })).toBeVisible()
  await act(() => api.deleteDocument('1'))
  expect(await screen.findByRole('link', { name: 'Files' })).toBeVisible()
  expect(count).toHaveBeenCalledTimes(2)
})

test('the menu works without the counts', async () => {
  vi.spyOn(api, 'getMyCounts').mockRejectedValue(new Error('offline'))
  openAs('user')
  expect(await screen.findByRole('link', { name: 'Tasks' })).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
})

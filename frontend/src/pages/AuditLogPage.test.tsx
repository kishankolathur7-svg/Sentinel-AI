import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api } from '../services/api'
import { session } from '../services/session'
import type { AuditEvent, Role } from '../types/api'

function makeEvent(id: string, changes: Partial<AuditEvent> = {}): AuditEvent {
  return {
    id,
    actor_id: 'actor-1',
    task_id: null,
    document_id: null,
    event_type: 'task.created',
    details: {},
    trace_id: 't',
    created_at: '2026-01-31T09:30:00Z',
    previous_hash: null,
    event_hash: null,
    ...changes,
  }
}

function openAs(role: Role, path = '/audit') {
  session.set({ accessToken: 'token', name: 'Test', role })
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => session.set(null))

test('shows who did what, to which item', async () => {
  vi.spyOn(api, 'listAuditEvents').mockResolvedValue({
    items: [
      makeEvent('1', { task_id: 'task-7' }),
      makeEvent('2', { event_type: 'document.uploaded', document_id: 'doc-8' }),
    ],
    next_cursor: null,
  })
  openAs('auditor')
  const table = await screen.findByRole('table')
  const [, first, second] = within(table).getAllByRole('row')
  expect(first).toHaveTextContent('Task created')
  expect(first).toHaveTextContent('actor-1')
  expect(first).toHaveTextContent('Task task-7')
  expect(second).toHaveTextContent('Document uploaded')
  expect(second).toHaveTextContent('Document doc-8')
})

test('shows an action it does not know yet, done by the system', async () => {
  vi.spyOn(api, 'listAuditEvents').mockResolvedValue({
    items: [makeEvent('1', { event_type: 'policy.denied', actor_id: null })],
    next_cursor: null,
  })
  openAs('admin')
  expect(await screen.findByText('Policy denied')).toBeVisible()
  expect(screen.getByText('System')).toBeVisible()
})

test('filters by action', async () => {
  const list = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValue({ items: [], next_cursor: null })
  openAs('auditor')
  await userEvent.selectOptions(await screen.findByLabelText('Action'), 'Document uploaded')
  expect(await screen.findByText('No events match')).toBeVisible()
  expect(list).toHaveBeenLastCalledWith({ type: 'document.uploaded' })
})

test('offers every action the API records', async () => {
  vi.spyOn(api, 'listAuditEvents').mockResolvedValue({ items: [], next_cursor: null })
  openAs('auditor')
  const options = within(await screen.findByLabelText('Action')).getAllByRole('option')
  expect(options.map((option) => (option as HTMLOptionElement).value)).toEqual([
    '',
    'document.uploaded',
    'document.processed',
    'document.failed',
    'document.deleted',
    'task.created',
    'task.started',
    'task.succeeded',
    'task.failed',
    'safety.input_passed',
    'safety.input_blocked',
    'safety.output_blocked',
    'safety.document_privacy_passed',
    'safety.document_blocked',
    'role.changed',
  ])
})

test('searches for an id only when asked, and keeps the filters on the next page', async () => {
  const list = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValue({ items: [makeEvent('1')], next_cursor: 'next' })
  openAs('auditor')
  await userEvent.type(await screen.findByLabelText('Find an id'), '  abc-1 ')
  expect(list).toHaveBeenCalledTimes(1)
  await userEvent.keyboard('{Enter}')
  await userEvent.click(await screen.findByRole('button', { name: 'Show more events' }))
  expect(list).toHaveBeenLastCalledWith({ search: 'abc-1', cursor: 'next' })
})

test('explains an id that cannot be right, without asking the API', async () => {
  const list = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValue({ items: [], next_cursor: null })
  openAs('auditor')
  const field = await screen.findByLabelText('Find an id')
  await userEvent.type(field, 'who was it?{Enter}')
  expect(field).toHaveAccessibleDescription(/Paste one complete id/)
  expect(field).toBeInvalid()
  expect(field).toHaveFocus()
  expect(list).toHaveBeenCalledTimes(1)
})

test('the last day is included, in the time zone of the reader', async () => {
  const list = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValue({ items: [], next_cursor: null })
  openAs('auditor')
  fireEvent.change(await screen.findByLabelText('From'), { target: { value: '2026-01-31' } })
  fireEvent.change(screen.getByLabelText('Up to and including'), {
    target: { value: '2026-01-31' },
  })
  await screen.findByText('No events match')
  expect(list).toHaveBeenLastCalledWith({
    from: new Date(2026, 0, 31).toISOString(),
    to: new Date(2026, 1, 1).toISOString(),
  })
})

test('a year that is still being typed is ignored', async () => {
  const list = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValue({ items: [], next_cursor: null })
  openAs('auditor')
  fireEvent.change(await screen.findByLabelText('From'), { target: { value: '0002-01-31' } })
  expect(await screen.findByText('No events yet')).toBeVisible()
  expect(list).toHaveBeenCalledTimes(1)
})

test('clears all filters at once', async () => {
  const list = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValue({ items: [makeEvent('1')], next_cursor: null })
  openAs('auditor')
  await screen.findByRole('table')
  expect(screen.queryByRole('button', { name: 'Clear all filters' })).toBeNull()
  await userEvent.selectOptions(screen.getByLabelText('Action'), 'Task failed')
  await userEvent.type(screen.getByLabelText('Find an id'), 'abc{Enter}')
  await userEvent.click(await screen.findByRole('button', { name: 'Clear all filters' }))
  await screen.findByRole('table')
  expect(list).toHaveBeenLastCalledWith({})
  expect(screen.getByLabelText('Action')).toHaveValue('')
  expect(screen.getByLabelText('Find an id')).toHaveValue('')
})

test('adds the next page below the first', async () => {
  const list = vi
    .spyOn(api, 'listAuditEvents')
    .mockResolvedValueOnce({ items: [makeEvent('1', { task_id: 'first' })], next_cursor: 'next' })
    .mockResolvedValueOnce({ items: [makeEvent('2', { task_id: 'second' })], next_cursor: null })
  openAs('auditor')
  await userEvent.click(await screen.findByRole('button', { name: 'Show more events' }))
  expect(await screen.findByText('Task second')).toBeVisible()
  expect(screen.getByText('Task first')).toBeVisible()
  expect(list).toHaveBeenLastCalledWith({ type: undefined, cursor: 'next' })
  expect(screen.queryByRole('button', { name: 'Show more events' })).toBeNull()
})

test('normal users get an explanation and no data is requested', async () => {
  const list = vi.spyOn(api, 'listAuditEvents')
  openAs('user')
  expect(await screen.findByText('Only auditors and admins can open this page')).toBeVisible()
  expect(list).not.toHaveBeenCalled()
})

test.each([
  ['user', false],
  ['auditor', true],
  ['admin', true],
] as const)('menu link to the audit log for %s: %s', (role, shown) => {
  openAs(role, '/tasks/new')
  expect(screen.queryByRole('link', { name: 'Audit log' }) !== null).toBe(shown)
})

import { render, screen, within } from '@testing-library/react'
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
  expect(await screen.findByText('No events with this action')).toBeVisible()
  expect(list).toHaveBeenLastCalledWith({ type: 'document.uploaded' })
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
  openAs(role, '/analytics')
  expect(screen.queryByRole('link', { name: 'Audit log' }) !== null).toBe(shown)
})

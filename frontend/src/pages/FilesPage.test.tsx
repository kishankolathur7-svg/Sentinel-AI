import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from '../App'
import { api, ApiError } from '../services/api'
import * as files from '../services/files'
import { session } from '../services/session'
import type { Document } from '../types/api'

function makeFile(id: string, changes: Partial<Document> = {}): Document {
  return {
    id,
    owner_id: 'me',
    filename: `${id}.csv`,
    content_type: 'text/csv',
    size_bytes: 2048,
    sha256: 'a'.repeat(64),
    status: 'READY',
    error: null,
    created_at: '2026-01-31T09:30:00Z',
    ...changes,
  }
}

const unreadable = (retryable: boolean) =>
  ({
    status: 'FAILED',
    error: { code: 'X', message: 'No text was found.', trace_id: 't', retryable },
  }) as const

function serverHas(...items: Document[]) {
  return vi.spyOn(api, 'listDocuments').mockResolvedValue({ items, next_cursor: null })
}

function open() {
  render(
    <MemoryRouter initialEntries={['/files']}>
      <App />
    </MemoryRouter>,
  )
}

/** The row of one file. */
async function row(name: string) {
  const heading = await screen.findByRole('heading', { name })
  return within(heading.closest('li')!)
}

/** Lets pretend time pass in small steps, because each look starts the timer of the next one. */
async function wait(seconds: number) {
  for (let second = 0; second < seconds; second++) {
    await act(() => vi.advanceTimersByTimeAsync(1_000))
  }
}

beforeEach(() => session.set({ accessToken: 'token', name: 'Alice', role: 'user' }))
afterEach(() => {
  vi.useRealTimers()
  session.set(null)
})

test('lists files with their size and status, and is marked in the menu', async () => {
  serverHas(makeFile('sales'), makeFile('scan', unreadable(false)))
  open()
  const sales = await row('sales.csv')
  expect(sales.getByText(/2\.0 KB/)).toBeVisible()
  expect(sales.getByText('Ready')).toBeVisible()
  const scan = await row('scan.csv')
  expect(scan.getByText('Could not be read')).toBeVisible()
  expect(scan.getByText('No text was found.')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Files' })).toHaveAttribute('aria-current', 'page')
})

test('without files it says how to add one', async () => {
  serverHas()
  open()
  expect(await screen.findByText('No files yet')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Create a task' })).toHaveAttribute('href', '/tasks/new')
})

test('a file that is being read shows by itself when it is ready', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  serverHas(makeFile('new', { status: 'UNREAD' }))
  const get = vi
    .spyOn(api, 'getDocument')
    .mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce(makeFile('new', { status: 'UNREAD' }))
    .mockResolvedValue(makeFile('new'))
  open()
  const file = await row('new.csv')
  expect(file.getByText('The AI is reading it')).toBeVisible()
  expect(file.queryByRole('button', { name: /Read again/ })).toBeNull()
  await wait(12)
  expect(file.getByText('Ready')).toBeVisible()
  await wait(300)
  expect(get).toHaveBeenCalledTimes(3) // it stops asking when the file is ready
})

test('it stops asking after a while, and then offers to read the file again', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  serverHas(makeFile('old', { status: 'UNREAD' }))
  const get = vi
    .spyOn(api, 'getDocument')
    .mockResolvedValue(makeFile('old', { status: 'UNREAD' }))
  open()
  const file = await row('old.csv')
  await wait(300)
  expect(file.getByText('Not read yet')).toBeVisible()
  expect(file.getByRole('button', { name: 'Read again old.csv' })).toBeVisible()
  const calls = get.mock.calls.length
  await wait(300)
  expect(get).toHaveBeenCalledTimes(calls)
})

test('reading again is only offered when it can help', async () => {
  serverHas(makeFile('busy', unreadable(true)), makeFile('scan', unreadable(false)))
  const again = vi
    .spyOn(api, 'readDocumentAgain')
    .mockResolvedValue(makeFile('busy', { status: 'UNREAD' }))
  open()
  expect((await row('scan.csv')).queryByRole('button', { name: /Read again/ })).toBeNull()
  const busy = await row('busy.csv')
  await userEvent.click(busy.getByRole('button', { name: 'Read again busy.csv' }))
  expect(again).toHaveBeenCalledWith('busy')
  expect(await busy.findByText('The AI is reading it')).toBeVisible()
  expect(busy.queryByText('No text was found.')).toBeNull()
})

test('downloads the file under its own name', async () => {
  serverHas(makeFile('sales'))
  const content = new Blob(['a'])
  vi.spyOn(api, 'downloadDocument').mockResolvedValue(content)
  const save = vi.spyOn(files, 'saveFile').mockImplementation(() => {})
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Download sales.csv' }))
  await waitFor(() => expect(save).toHaveBeenCalledWith(content, 'sales.csv'))
})

test('a failed download says why', async () => {
  serverHas(makeFile('sales'))
  vi.spyOn(api, 'downloadDocument').mockRejectedValue(
    new ApiError(404, { code: 'FILE_MISSING', message: 'This file is not here any more' }),
  )
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Download sales.csv' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('This file is not here any more')
})

test('nothing is deleted before the person confirms', async () => {
  serverHas(makeFile('sales'))
  const remove = vi.spyOn(api, 'deleteDocument')
  open()
  const button = await screen.findByRole('button', { name: 'Delete sales.csv' })
  await userEvent.click(button)
  expect(screen.getByRole('button', { name: 'Keep it' })).toHaveFocus()
  await userEvent.keyboard('{Enter}')
  expect(screen.queryByRole('button', { name: 'Delete for good' })).toBeNull()
  expect(button).toHaveFocus()
  expect(remove).not.toHaveBeenCalled()
})

test('after deleting, the file is gone and the message is read out', async () => {
  serverHas(makeFile('sales'), makeFile('other'))
  const remove = vi.spyOn(api, 'deleteDocument').mockResolvedValue()
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Delete sales.csv' }))
  await userEvent.click(screen.getByRole('button', { name: 'Delete for good' }))
  const message = await screen.findByText('sales.csv was deleted.')
  expect(message).toHaveFocus()
  expect(remove).toHaveBeenCalledWith('sales')
  expect(screen.queryByRole('heading', { name: 'sales.csv' })).toBeNull()
  expect(screen.getByRole('heading', { name: 'other.csv' })).toBeVisible()
})

test('a file that could not be deleted stays, with the reason', async () => {
  serverHas(makeFile('sales'))
  vi.spyOn(api, 'deleteDocument').mockRejectedValue(new Error('The database cannot be reached'))
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Delete sales.csv' }))
  await userEvent.click(screen.getByRole('button', { name: 'Delete for good' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The database cannot be reached')
  expect(screen.getByRole('heading', { name: 'sales.csv' })).toBeVisible()
})

test('adds the next page below the first', async () => {
  const list = vi
    .spyOn(api, 'listDocuments')
    .mockResolvedValueOnce({ items: [makeFile('first')], next_cursor: 'next' })
    .mockResolvedValueOnce({ items: [makeFile('second')], next_cursor: null })
  open()
  await userEvent.click(await screen.findByRole('button', { name: 'Show more files' }))
  expect(await screen.findByRole('heading', { name: 'second.csv' })).toBeVisible()
  expect(screen.getByRole('heading', { name: 'first.csv' })).toBeVisible()
  expect(list).toHaveBeenLastCalledWith({ cursor: 'next' })
})

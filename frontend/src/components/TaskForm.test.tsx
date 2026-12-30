import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { beforeEach, expect, test, vi } from 'vitest'
import { api, ApiError } from '../services/api'
import type { Document, Task } from '../types/api'
import { TaskForm } from './TaskForm'

const TASK = { id: 'task-1' } as Task
const CSV = new File(['a,b\n1,2\n'], 'sales.csv', { type: 'text/csv' })
const OFFLINE = new ApiError(0, { code: 'API_UNREACHABLE', message: 'The server did not answer.' })

const onCreated = vi.fn()
const fileField = () => screen.getByLabelText(/file/i)
const requestField = () => screen.getByLabelText('What do you need?')
const submit = () => userEvent.click(screen.getByRole('button', { name: 'Start the task' }))

beforeEach(() => {
  onCreated.mockReset()
  vi.spyOn(api, 'uploadDocument').mockResolvedValue({ id: 'doc-1' } as Document)
  vi.spyOn(api, 'createTask').mockResolvedValue(TASK)
  render(<TaskForm onCreated={onCreated} />, { wrapper: MemoryRouter })
})

test('uploads the file, then creates the task', async () => {
  await userEvent.upload(fileField(), CSV)
  await userEvent.type(requestField(), '  Total sales?  ')
  await submit()

  expect(api.uploadDocument).toHaveBeenCalledWith(CSV)
  expect(api.createTask).toHaveBeenCalledWith(
    { request: 'Total sales?', document_id: 'doc-1' },
    expect.any(String),
  )
  expect(onCreated).toHaveBeenCalledWith(TASK)
})

test('works with the keyboard only', async () => {
  await userEvent.tab()
  await userEvent.keyboard('Hello')
  expect(requestField()).toHaveValue('Hello')
  await userEvent.tab()
  expect(screen.getByRole('link', { name: 'the files you added before' })).toHaveFocus()
  await userEvent.tab()
  expect(fileField()).toHaveFocus()
  await userEvent.tab()
  await userEvent.keyboard('{Enter}')
  expect(onCreated).toHaveBeenCalledWith(TASK)
})

test('an empty request shows an error and moves focus to the field', async () => {
  await submit()
  expect(requestField()).toHaveFocus()
  expect(requestField()).toBeInvalid()
  expect(requestField()).toHaveAccessibleDescription(/write what you need first/i)
  expect(api.createTask).not.toHaveBeenCalled()
})

test.each([
  ['wrong type', new File(['x'], 'photo.png'), /csv, pdf or txt file/i],
  ['too big', new File([new Uint8Array(10 * 1024 * 1024 + 1)], 'big.csv'), /10 MB or less/i],
  ['empty', new File([], 'empty.csv'), /file is empty/i],
])('refuses a file: %s', async (_name, file, message) => {
  await userEvent.setup({ applyAccept: false }).upload(fileField(), file)
  await userEvent.type(requestField(), 'Hello')
  await submit()
  expect(fileField()).toHaveAccessibleDescription(message)
  expect(api.uploadDocument).not.toHaveBeenCalled()
})

test('trying again reuses the upload and the idempotency key', async () => {
  vi.mocked(api.createTask).mockRejectedValueOnce(OFFLINE)
  await userEvent.upload(fileField(), CSV)
  await userEvent.type(requestField(), 'Hello')
  await submit()
  expect(screen.getByRole('alert')).toHaveTextContent('The server did not answer.')

  await submit()
  expect(onCreated).toHaveBeenCalledWith(TASK)
  expect(api.uploadDocument).toHaveBeenCalledTimes(1)
  const [first, second] = vi.mocked(api.createTask).mock.calls
  expect(second).toEqual(first)
})

test('changed text gets a new idempotency key', async () => {
  vi.mocked(api.createTask).mockRejectedValueOnce(OFFLINE)
  await userEvent.type(requestField(), 'Hello')
  await submit()
  await userEvent.type(requestField(), ' again')
  await submit()
  const [first, second] = vi.mocked(api.createTask).mock.calls
  expect(second[1]).not.toBe(first[1])
})

test('clicking twice sends one task', async () => {
  let finish: (task: Task) => void = () => {}
  vi.mocked(api.createTask).mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
  await userEvent.type(requestField(), 'Hello')
  await submit()
  await userEvent.click(screen.getByRole('button', { name: 'Starting…' }))
  expect(api.createTask).toHaveBeenCalledTimes(1)
  finish(TASK)
  await vi.waitFor(() => expect(onCreated).toHaveBeenCalledTimes(1))
})

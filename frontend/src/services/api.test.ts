import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api } from './api'
import { session } from './session'

function serverAnswers(status: number, body: string) {
  return vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(body, { status }))
}

beforeEach(() => session.set({ accessToken: 'my-token', name: 'Alice', role: 'user' }))
afterEach(() => session.set(null))

test('sends the login token', async () => {
  const fetch = serverAnswers(200, '{"items":[],"next_cursor":null}')
  await api.listTasks()
  const headers = fetch.mock.calls[0][1]?.headers as Headers
  expect(headers.get('Authorization')).toBe('Bearer my-token')
})

test('keeps the code and trace id from the shared error format', async () => {
  serverAnswers(
    404,
    '{"error":{"code":"NOT_FOUND","message":"Task not found","trace_id":"t1","retryable":false}}',
  )
  await expect(api.getTask('x')).rejects.toMatchObject({
    status: 404,
    code: 'NOT_FOUND',
    message: 'Task not found',
    traceId: 't1',
  })
  expect(session.get()).not.toBeNull()
})

test('a refused token logs the user out and says why', async () => {
  serverAnswers(401, '{"error":{"code":"AUTH_TOKEN_EXPIRED","message":"Expired"}}')
  await expect(api.listTasks()).rejects.toMatchObject({ code: 'AUTH_TOKEN_EXPIRED' })
  expect(session.get()).toBeNull()
  expect(session.wasEndedByServer()).toBe(true)
})

test('explains when the API is not running', async () => {
  serverAnswers(502, '<html>Bad gateway</html>')
  await expect(api.listTasks()).rejects.toMatchObject({ code: 'API_UNREACHABLE', status: 502 })
  vi.mocked(fetch).mockRejectedValue(new TypeError('offline'))
  await expect(api.listTasks()).rejects.toMatchObject({ code: 'API_UNREACHABLE' })
})

test('a file is downloaded as it is, also when it is not JSON', async () => {
  serverAnswers(200, 'month,total')
  expect(await (await api.downloadDocument('1')).text()).toBe('month,total')
})

test('a download that fails says why', async () => {
  serverAnswers(404, '{"error":{"code":"FILE_MISSING","message":"Gone","trace_id":"t"}}')
  await expect(api.downloadDocument('1')).rejects.toMatchObject({ code: 'FILE_MISSING' })
})

test('deleting works although the answer is empty', async () => {
  const fetch = vi
    .spyOn(globalThis, 'fetch')
    .mockResolvedValue(new Response(null, { status: 204 }))
  await expect(api.deleteDocument('a/b')).resolves.toBeUndefined()
  expect(fetch.mock.calls[0][0]).toBe('/api/v1/documents/a%2Fb')
  expect(fetch.mock.calls[0][1]?.method).toBe('DELETE')
})

test('leaves unused audit filters out of the address', async () => {
  const fetch = serverAnswers(200, '{"items":[],"next_cursor":null}')
  await api.listAuditEvents({ type: 'task.created' })
  expect(fetch.mock.calls[0][0]).toBe('/api/v1/audit/events?type=task.created')
})

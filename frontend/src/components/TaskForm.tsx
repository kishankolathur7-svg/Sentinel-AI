import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { api } from '../services/api'
import type { Document, Task } from '../types/api'
import { ErrorMessage } from './Feedback'
import { Stop } from './Stop'

const MAX_FILE_BYTES = 10 * 1024 * 1024
const MAX_REQUEST_LENGTH = 4000
const QUESTION = 'block pt-0.5 font-sign text-[2.375rem] leading-[0.95] font-extrabold'

/** Quick checks for fast feedback. The API checks everything again. */
function findFileProblem(file: File | null): string | null {
  if (!file) return null
  if (!/\.(csv|pdf|txt)$/i.test(file.name)) return 'Choose a CSV, PDF or TXT file.'
  if (file.size > MAX_FILE_BYTES) return 'Choose a file of 10 MB or less.'
  if (file.size === 0) return 'This file is empty. Choose another one.'
  return null
}

function findRequestProblem(request: string): string | null {
  if (!request) return 'Write what you need first.'
  if (request.length > MAX_REQUEST_LENGTH) return `Use ${MAX_REQUEST_LENGTH} characters or fewer.`
  return null
}

export function TaskForm({ onCreated }: { onCreated: (task: Task) => void }) {
  const [request, setRequest] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [problems, setProblems] = useState<{ file: string | null; request: string | null }>({
    file: null,
    request: null,
  })
  const [error, setError] = useState<Error | null>(null)
  const [sending, setSending] = useState(false)

  const fileInput = useRef<HTMLInputElement>(null)
  const requestInput = useRef<HTMLTextAreaElement>(null)
  // Remembered so that trying again neither uploads the file twice nor creates a second task.
  const uploaded = useRef<{ file: File; document: Document } | null>(null)
  const attempt = useRef<{ body: string; key: string } | null>(null)

  async function send() {
    let documentId: string | null = null
    if (file) {
      if (uploaded.current?.file !== file) {
        uploaded.current = { file, document: await api.uploadDocument(file) }
      }
      documentId = uploaded.current.document.id
    }

    const task = { request: request.trim(), document_id: documentId }
    const body = JSON.stringify(task)
    if (attempt.current?.body !== body) attempt.current = { body, key: crypto.randomUUID() }
    return api.createTask(task, attempt.current.key)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (sending) return

    const found = { file: findFileProblem(file), request: findRequestProblem(request.trim()) }
    setProblems(found)
    setError(null)
    if (found.request) return requestInput.current?.focus()
    if (found.file) return fileInput.current?.focus()

    setSending(true)
    try {
      onCreated(await send())
    } catch (cause) {
      setError(cause as Error)
    } finally {
      setSending(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <ol>
        <Stop>
          <label htmlFor="request" className={QUESTION}>
            What do you need?
          </label>
          <textarea
            ref={requestInput}
            id="request"
            rows={5}
            className="field mt-3.5"
            placeholder="Which month had the highest sales?"
            aria-describedby="request-error"
            aria-invalid={problems.request !== null}
            aria-required="true"
            value={request}
            onChange={(event) => setRequest(event.target.value)}
          />
          <p id="request-error" className="field-error">
            {problems.request}
          </p>
        </Stop>
        <Stop>
          <label htmlFor="file" className={QUESTION}>
            Add a file, if it helps
          </label>
          <p id="file-hint" className="hint">
            CSV, PDF or TXT, up to 10 MB. The AI answers only from your own files. Without a new one,
            it looks in <Link to="/files">the files you added before</Link>.
          </p>
          <input
            ref={fileInput}
            id="file"
            type="file"
            accept=".csv,.pdf,.txt"
            className="field border-dashed py-5 file:mr-4 file:cursor-pointer file:rounded-full file:border-0 file:bg-ink file:px-5 file:py-2 file:font-bold file:text-white"
            aria-describedby="file-hint file-error"
            aria-invalid={problems.file !== null}
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
          <p id="file-error" className="field-error">
            {problems.file}
          </p>
        </Stop>
        <Stop last>
          {error && (
            <div className="mb-5">
              <ErrorMessage error={error} />
            </div>
          )}
          <button type="submit" className="button" aria-disabled={sending}>
            {sending ? 'Starting…' : 'Start the task'}
          </button>
        </Stop>
      </ol>
    </form>
  )
}

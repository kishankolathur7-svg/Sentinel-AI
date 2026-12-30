import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { DateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { usePages } from '../hooks/usePages'
import { api } from '../services/api'
import { formatSize, saveFile } from '../services/files'
import type { Document, DocumentPage, DocumentStatus } from '../types/api'

const loadFiles = () => api.listDocuments()

export function FilesPage() {
  const { state, reload } = useLoad(loadFiles)
  return (
    <Page
      title="Your files"
      intro="The AI answers only from these files. Other people on this website cannot see them."
      action={
        <Link to="/tasks/new" className="button">
          New task
        </Link>
      }
    >
      {state.status === 'loading' && <Loading what="files" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && <FileList firstPage={state.data} />}
    </Page>
  )
}

function FileList({ firstPage }: { firstPage: DocumentPage }) {
  const { items, hasMore, loadMore, loadingMore, error } = usePages(firstPage, (cursor) =>
    api.listDocuments({ cursor }),
  )
  const [deleted, setDeleted] = useState<Document[]>([])
  const message = useRef<HTMLParagraphElement>(null)
  const files = items.filter((file) => !deleted.some(({ id }) => id === file.id))

  // The button that had the focus is gone, so the message takes it over.
  useEffect(() => {
    if (deleted.length > 0) message.current?.focus()
  }, [deleted])

  return (
    <>
      {deleted.length > 0 && (
        <p ref={message} tabIndex={-1} role="status" className="mb-4 font-bold break-words">
          {deleted[deleted.length - 1].filename} was deleted.
        </p>
      )}
      {files.length === 0 && !hasMore ? (
        <Empty title="No files yet">
          You add a file when you ask a question. <Link to="/tasks/new">Create a task</Link>
        </Empty>
      ) : (
        <ul className="space-y-0.75">
          {files.map((file) => (
            <FileRow
              key={file.id}
              file={file}
              onDeleted={() => setDeleted((before) => [...before, file])}
            />
          ))}
        </ul>
      )}
      <div className="mt-5 space-y-4">
        {error && <ErrorMessage error={error} />}
        {hasMore && (
          <button
            type="button"
            className="button-quiet"
            aria-disabled={loadingMore}
            onClick={loadMore}
          >
            {loadingMore ? 'Loading…' : 'Show more files'}
          </button>
        )}
      </div>
    </>
  )
}

const STATUS: Record<DocumentStatus, { label: string; mark: string }> = {
  UNREAD: { label: 'Not read yet', mark: 'size-6.5 rounded-full border-6 border-off bg-white' },
  READY: { label: 'Ready', mark: 'size-6.5 rounded-full bg-ink' },
  FAILED: { label: 'Could not be read', mark: 'mx-[9px] h-6.5 w-2 bg-ink' },
}

function FileRow({ file: listed, onDeleted }: { file: Document; onDeleted: () => void }) {
  const { file, waiting, readAgain } = useReadingProgress(listed)
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const deleteButton = useRef<HTMLButtonElement>(null)

  async function run(work: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await work()
    } catch (cause) {
      setError(cause as Error)
    } finally {
      setBusy(false)
    }
  }

  const { label, mark } = STATUS[file.status]
  const canTryAgain =
    file.status === 'FAILED' ? file.error?.retryable : file.status === 'UNREAD' && !waiting

  return (
    <li className="bg-white px-5 py-5 sm:px-6">
      <div className="grid gap-x-8 gap-y-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,14rem)_auto] xl:items-center">
        <div className="min-w-0">
          <h2 className="font-sans text-[1.1875rem] leading-tight font-bold break-words">
            {file.filename}
          </h2>
          <p className="pt-1.5 text-base text-muted">
            {formatSize(file.size_bytes)}, added <DateTime value={file.created_at} />
          </p>
        </div>
        <p role="status" className="flex items-center gap-3 font-bold">
          <span aria-hidden="true" className={`flex-none ${mark}`} />
          {file.status === 'UNREAD' && waiting ? 'The AI is reading it' : label}
        </p>
        <div className="flex flex-wrap gap-2.5">
          {canTryAgain && (
            <button
              type="button"
              className="button-quiet"
              aria-label={`Read again ${file.filename}`}
              aria-disabled={busy}
              onClick={() => run(readAgain)}
            >
              Read again
            </button>
          )}
          <button
            type="button"
            className="button-quiet"
            aria-label={`Download ${file.filename}`}
            aria-disabled={busy}
            onClick={() =>
              run(async () => saveFile(await api.downloadDocument(file.id), file.filename))
            }
          >
            Download
          </button>
          <button
            ref={deleteButton}
            type="button"
            className="button-quiet"
            aria-label={`Delete ${file.filename}`}
            aria-expanded={asking}
            aria-disabled={busy}
            onClick={() => setAsking(true)}
          >
            Delete
          </button>
        </div>
      </div>
      {file.status === 'FAILED' && file.error && (
        <p className="mt-3 font-bold text-error">{file.error.message}</p>
      )}
      {asking && (
        <div role="group" aria-label={`Delete ${file.filename}?`} className="mt-4 border-t-2 border-ink pt-4">
          <p className="max-w-prose">
            Delete this file for good? You cannot undo this. Tasks that used it stay, with their
            answers.
          </p>
          <div className="mt-3 flex flex-wrap gap-2.5">
            <button
              type="button"
              autoFocus
              className="button-quiet"
              onClick={() => {
                setAsking(false)
                deleteButton.current?.focus()
              }}
            >
              Keep it
            </button>
            <button
              type="button"
              className="button"
              aria-disabled={busy}
              onClick={() =>
                run(async () => {
                  await api.deleteDocument(file.id)
                  onDeleted()
                })
              }
            >
              {busy ? 'Deleting…' : 'Delete for good'}
            </button>
          </div>
        </div>
      )}
      {error && (
        <div className="mt-4">
          <ErrorMessage error={error} />
        </div>
      )}
    </li>
  )
}

/** After about 2 minutes without news it stops asking. */
const LOOKS = 12
const waitBefore = (look: number) => Math.min(2_000 * 1.3 ** look, 20_000)

/** Looks again, less and less often, until the AI has read the file. */
function useReadingProgress(listed: Document) {
  const [file, setFile] = useState(listed)
  const [look, setLook] = useState(0)
  const waiting = file.status === 'UNREAD' && look < LOOKS

  useEffect(() => {
    if (!waiting) return
    let active = true
    const timer = setTimeout(async () => {
      // A failed look is not worth a message: the next one may work.
      const fresh = await api.getDocument(listed.id).catch(() => null)
      if (!active) return
      if (fresh) setFile(fresh)
      setLook(look + 1)
    }, waitBefore(look))
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [waiting, look, listed.id])

  const readAgain = useCallback(async () => {
    setFile(await api.readDocumentAgain(listed.id))
    setLook(0)
  }, [listed.id])

  return { file, waiting, readAgain }
}

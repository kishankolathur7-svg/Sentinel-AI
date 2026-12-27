import { useCallback, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { DateTime } from '../components/DateTime'
import { ErrorMessage, Loading } from '../components/Feedback'
import { MockLabel } from '../components/MockLabel'
import { Page } from '../components/Page'
import { StatusBadge } from '../components/StatusBadge'
import { useLoad } from '../hooks/useLoad'
import { api } from '../services/api'
import type { Task } from '../types/api'

export function TaskDetailPage() {
  const { taskId = '' } = useParams()
  return (
    <Page title="Task details">
      <p className="-mt-4 mb-6">
        <Link to="/tasks">Back to all tasks</Link>
      </p>
      <TaskLoader key={taskId} id={taskId} />
    </Page>
  )
}

function TaskLoader({ id }: { id: string }) {
  const load = useCallback(() => api.getTask(id), [id])
  const { state, reload, reloading } = useLoad(load)

  if (state.status === 'loading') return <Loading what="task" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  return <TaskDetails task={state.data} refreshing={reloading} onRefresh={reload} />
}

interface DetailsProps {
  task: Task
  refreshing: boolean
  onRefresh: () => void
}

function TaskDetails({ task, refreshing, onRefresh }: DetailsProps) {
  return (
    <div className="space-y-8">
      <dl className="border-y-2 border-ink bg-white">
        <Row label="Status">
          <div className="flex flex-wrap items-center gap-3">
            <StatusBadge status={task.status} />
            {task.is_mock && <MockLabel />}
            <button
              type="button"
              className="button-quiet"
              aria-disabled={refreshing}
              onClick={onRefresh}
            >
              {refreshing ? 'Refreshing…' : 'Refresh status'}
            </button>
          </div>
        </Row>
        <Row label="Request">
          <p className="break-words whitespace-pre-wrap">{task.request}</p>
        </Row>
        <Row label="File">
          {task.document_id ? <DocumentName id={task.document_id} /> : 'No file'}
        </Row>
        <Row label="Created">
          <DateTime value={task.created_at} />
        </Row>
        <Row label="Finished">
          {task.completed_at ? <DateTime value={task.completed_at} /> : 'Not finished'}
        </Row>
        <Row label="Trace id">
          <span className="break-all">{task.trace_id}</span>
        </Row>
      </dl>

      <section aria-labelledby="result">
        <h2 id="result">Result</h2>
        <div className="mt-2 max-w-prose">
          <Result task={task} />
        </div>
      </section>

      <section aria-labelledby="timeline">
        <h2 id="timeline">Audit timeline</h2>
        <p className="mt-2 max-w-prose">
          Not built yet. Every step the agent takes on this task will be listed here.
        </p>
      </section>
    </div>
  )
}

function Result({ task }: { task: Task }) {
  if (task.error) return <p className="font-semibold text-pencil">{task.error.message}</p>
  if (task.result) {
    return (
      <>
        {task.is_mock && <p className="mb-2">This is mock data, not a real AI result.</p>}
        <pre className="overflow-x-auto border border-line bg-white p-4 text-sm">
          {JSON.stringify(task.result, null, 2)}
        </pre>
      </>
    )
  }
  return task.is_mock ? (
    <p>
      No result. This is a mock task: the worker that runs tasks is not built yet, so it stays
      queued.
    </p>
  ) : (
    <p>No result yet.</p>
  )
}

function DocumentName({ id }: { id: string }) {
  const load = useCallback(() => api.getDocument(id), [id])
  const { state } = useLoad(load)
  if (state.status === 'loading') return <span className="text-muted">Loading file name…</span>
  if (state.status === 'error') return <span>File details could not be loaded</span>
  const { filename, size_bytes } = state.data
  return (
    <span className="break-all">
      {filename} ({formatSize(size_bytes)})
    </span>
  )
}

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} bytes`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 px-4 py-3 odd:bg-stripe sm:grid-cols-[8rem_1fr] sm:items-center sm:gap-4">
      <dt className="font-semibold">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  )
}

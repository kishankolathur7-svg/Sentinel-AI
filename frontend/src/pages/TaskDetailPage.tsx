import { useCallback, useEffect, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import { DateTime } from '../components/DateTime'
import { ErrorMessage, Loading } from '../components/Feedback'
import { MockLabel } from '../components/MockLabel'
import { Page } from '../components/Page'
import { STATUS_LABELS } from '../components/StatusLine'
import { Stop } from '../components/Stop'
import { useLoad } from '../hooks/useLoad'
import { api } from '../services/api'
import type { Task, TaskAnswer, TaskStatus } from '../types/api'

const HEADING_LENGTH = 80

/** Requests can be thousands of characters long. The complete text is shown below the heading. */
function shorten(request: string) {
  if (request.length <= HEADING_LENGTH) return request
  return `${request.slice(0, HEADING_LENGTH).trimEnd()}…`
}

export function TaskDetailPage() {
  const { taskId = '' } = useParams()
  // The key starts fresh when the address changes to another task.
  return <TaskLoader key={taskId} id={taskId} />
}

function TaskLoader({ id }: { id: string }) {
  const load = useCallback(() => api.getTask(id), [id])
  const { state, reload, reloading } = useLoad(load)
  const task = state.status === 'ready' ? state.data : null
  useRefreshWhileWorking(task, reload)

  return (
    <Page
      title={state.status === 'ready' ? shorten(state.data.request) : 'Task'}
      before={
        <Link to="/tasks" className="mb-2 inline-block py-1.5">
          Back to your tasks
        </Link>
      }
    >
      {state.status === 'loading' && <Loading what="task" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && (
        <TaskDetails task={state.data} refreshing={reloading} onRefresh={reload} />
      )}
    </Page>
  )
}

const isWorking = ({ status }: Task) => status === 'QUEUED' || status === 'RUNNING'

/** Looks again every 2 seconds, and less often once a task takes more than a minute. */
function useRefreshWhileWorking(task: Task | null, reload: () => void) {
  useEffect(() => {
    if (!task || !isWorking(task)) return
    const age = Date.now() - Date.parse(task.created_at)
    const timer = setTimeout(reload, age < 60_000 ? 2_000 : 15_000)
    return () => clearTimeout(timer)
    // `task` is a new object after every load, so this runs once for each answer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [task])
}

interface DetailsProps {
  task: Task
  refreshing: boolean
  onRefresh: () => void
}

function TaskDetails({ task, refreshing, onRefresh }: DetailsProps) {
  return (
    <div className="grid items-start gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1fr)]">
      <div className="space-y-8 lg:order-last">
        {task.status === 'WAITING_APPROVAL' && (
          <section className="bg-signal p-[clamp(1.4rem,2.6vw,2.1rem)] text-white">
            <h2 className="text-5xl">This task needs a decision</h2>
            <p className="mt-2 text-lg">
              The AI has stopped. Approving and rejecting on this page is not built yet.
            </p>
          </section>
        )}
        <section aria-labelledby="result" className="bg-white p-[clamp(1.4rem,2.6vw,2.1rem)]">
          <h2 id="result" className="mb-3">
            Result
          </h2>
          <div aria-live="polite">
            <Result task={task} />
          </div>
        </section>
        <dl className="border-b-2 border-ink">
          {task.request.length > HEADING_LENGTH && (
            <Row label="Request">
              <p className="whitespace-pre-wrap">{task.request}</p>
            </Row>
          )}
          <Row label="File">
            {task.document_id ? <DocumentName id={task.document_id} /> : 'No file'}
          </Row>
          <Row label="Created">
            <DateTime value={task.created_at} />
          </Row>
          <Row label="Finished">
            {task.completed_at ? <DateTime value={task.completed_at} /> : 'Not finished'}
          </Row>
          <Row label="Trace id">{task.trace_id}</Row>
        </dl>
      </div>

      <section aria-labelledby="steps">
        <h2 id="steps" className="mb-6">
          Every step so far
        </h2>
        <ol>
          <Stop>
            <p className="pt-1.5 text-[1.1875rem] font-bold">You asked</p>
            <p className="text-muted">
              <DateTime value={task.created_at} />
            </p>
          </Stop>
          <Stop last look={STOP_LOOKS[task.status] ?? 'reached'}>
            <div className="flex flex-wrap items-center gap-3 pt-1.5">
              <p className="text-[1.1875rem] font-bold">{STATUS_LABELS[task.status]}</p>
              {task.is_mock && <MockLabel />}
            </div>
            {task.completed_at && (
              <p className="text-muted">
                <DateTime value={task.completed_at} />
              </p>
            )}
            {isWorking(task) && <p className="text-muted">This page updates by itself.</p>}
            {!isWorking(task) && !task.completed_at && (
              <button
                type="button"
                className="button-quiet mt-4"
                aria-disabled={refreshing}
                onClick={onRefresh}
              >
                {refreshing ? 'Refreshing…' : 'Refresh status'}
              </button>
            )}
          </Stop>
        </ol>
        <p className="mt-8 max-w-prose text-muted">
          Not built yet: each step the AI takes on this task will be a stop on this line.
        </p>
      </section>
    </div>
  )
}

const STOP_LOOKS: Partial<Record<TaskStatus, 'ahead' | 'turn'>> = {
  QUEUED: 'ahead',
  WAITING_APPROVAL: 'turn',
}

function Result({ task }: { task: Task }) {
  if (task.error) {
    return (
      <>
        <p className="text-lg font-bold text-error">{task.error.message}</p>
        <Link to="/tasks/new" className="button-quiet mt-4">
          Start a new task
        </Link>
      </>
    )
  }
  if (!task.result) {
    if (task.completed_at) return <p>No result.</p>
    return <p>{isWorking(task) ? 'The AI is working on it.' : 'No result yet.'}</p>
  }
  return (
    <>
      {task.is_mock && (
        <p className="mb-4 border-2 border-dashed border-muted p-3 text-muted">
          This is a pretend answer, because no real AI is connected yet.
        </p>
      )}
      {isAnswer(task.result) ? (
        <Answer {...task.result} />
      ) : (
        <pre className="overflow-x-auto bg-ground p-4 text-base">
          {JSON.stringify(task.result, null, 2)}
        </pre>
      )}
    </>
  )
}

function isAnswer(result: object): result is TaskAnswer {
  return 'answer' in result && 'sources' in result
}

function Answer({ answer, sources }: TaskAnswer) {
  return (
    <>
      <p className="max-w-prose text-lg break-words whitespace-pre-wrap">{answer}</p>
      {sources.length > 0 && (
        <>
          <h3 className="mt-6 mb-1.5 text-2xl">{sources.length === 1 ? 'Source' : 'Sources'}</h3>
          <ul>
            {sources.map((source) => (
              <li key={source.document_id} className="border-t-2 border-ink py-2 break-all">
                {source.filename}
              </li>
            ))}
          </ul>
        </>
      )}
    </>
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
    <div className="grid grid-cols-[6rem_minmax(0,1fr)] gap-4 border-t-2 border-ink py-3">
      <dt className="font-semibold">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  )
}

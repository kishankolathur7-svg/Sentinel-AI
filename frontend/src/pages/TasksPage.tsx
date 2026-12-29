import { useCallback, useState } from 'react'
import { Link } from 'react-router'
import { DateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { MockLabel } from '../components/MockLabel'
import { Page } from '../components/Page'
import { STATUS_LABELS, StatusLine } from '../components/StatusLine'
import { useLoad } from '../hooks/useLoad'
import { usePages } from '../hooks/usePages'
import { api } from '../services/api'
import type { TaskPage, TaskStatus } from '../types/api'

const STATUSES = Object.keys(STATUS_LABELS) as TaskStatus[]

export function TasksPage() {
  const [status, setStatus] = useState<TaskStatus | ''>('')

  return (
    <Page
      title="Your tasks"
      action={
        <Link to="/tasks/new" className="button">
          New task
        </Link>
      }
    >
      <WaitingForYou />
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <h2>All tasks</h2>
        <div className="flex items-center gap-3">
          <label htmlFor="status" className="font-semibold">
            Status
          </label>
          <select
            id="status"
            className="field min-h-12 w-auto"
            value={status}
            onChange={(event) => setStatus(event.target.value as TaskStatus | '')}
          >
            <option value="">All</option>
            {STATUSES.map((value) => (
              <option key={value} value={value}>
                {STATUS_LABELS[value]}
              </option>
            ))}
          </select>
        </div>
      </div>
      {/* The key starts a fresh list whenever the filter changes. */}
      <TaskList key={status} status={status || undefined} />
    </Page>
  )
}

const loadWaiting = () => api.listTasks({ status: 'WAITING_APPROVAL' })

/** Extra help on top of the list, so it stays silent while loading or when it fails. */
function WaitingForYou() {
  const { state } = useLoad(loadWaiting)
  if (state.status !== 'ready' || state.data.items.length === 0) return null

  const { items, next_cursor } = state.data
  const count = `${items.length}${next_cursor ? ' or more' : ''}`
  return (
    <section
      aria-labelledby="waiting"
      className="mb-11 bg-signal p-[clamp(1.5rem,3vw,2.5rem)] text-white"
    >
      <h2 id="waiting" className="font-sans text-lg leading-normal font-semibold">
        {items.length === 1 ? 'One task is waiting for you' : `${count} tasks are waiting for you`}
      </h2>
      <p className="mt-2 mb-6 line-clamp-3 max-w-[22em] font-sign text-[clamp(2.5rem,4.6vw,3.9rem)] leading-[0.92] font-extrabold break-words">
        {items[0].request}
      </p>
      <Link to={`/tasks/${items[0].id}`} className="button border-white bg-white text-ink">
        Open the task
      </Link>
    </section>
  )
}

function TaskList({ status }: { status?: TaskStatus }) {
  const load = useCallback(() => api.listTasks({ status }), [status])
  const { state, reload } = useLoad(load)

  if (state.status === 'loading') return <Loading what="tasks" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  if (state.data.items.length === 0) {
    return status ? (
      <Empty title="No tasks with this status">Choose another status to see more tasks.</Empty>
    ) : (
      <Empty title="No tasks yet">
        Ask a question, and add a file if it helps.{' '}
        <Link to="/tasks/new">Create your first task</Link>
      </Empty>
    )
  }
  return <TaskRows firstPage={state.data} status={status} />
}

function TaskRows({ firstPage, status }: { firstPage: TaskPage; status?: TaskStatus }) {
  const { items, hasMore, loadMore, loadingMore, error } = usePages(firstPage, (cursor) =>
    api.listTasks({ status, cursor }),
  )

  return (
    <>
      <ul className="space-y-0.75">
        {items.map((task) => (
          <li
            key={task.id}
            className="grid gap-x-8 gap-y-3 bg-white px-5 py-5 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,24rem)] lg:items-center"
          >
            <div className="min-w-0">
              <Link
                to={`/tasks/${task.id}`}
                className="line-clamp-2 text-[1.1875rem] leading-tight font-bold break-words"
              >
                {task.request}
              </Link>
              <p className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1.5 text-base text-muted">
                <DateTime value={task.created_at} />
                {task.is_mock && <MockLabel />}
              </p>
            </div>
            <StatusLine status={task.status} />
          </li>
        ))}
      </ul>
      <div className="mt-5 space-y-4">
        {error && <ErrorMessage error={error} />}
        {hasMore && (
          <button
            type="button"
            className="button-quiet"
            aria-disabled={loadingMore}
            onClick={loadMore}
          >
            {loadingMore ? 'Loading…' : 'Show more tasks'}
          </button>
        )}
      </div>
    </>
  )
}

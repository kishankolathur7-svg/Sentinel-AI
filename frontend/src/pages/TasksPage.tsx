import { useCallback, useState } from 'react'
import { Link } from 'react-router'
import { DateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { MockLabel } from '../components/MockLabel'
import { Page } from '../components/Page'
import { StatusBadge } from '../components/StatusBadge'
import { useLoad } from '../hooks/useLoad'
import { usePages } from '../hooks/usePages'
import { api } from '../services/api'
import type { TaskPage, TaskStatus } from '../types/api'

const FILTERS: { value: TaskStatus | ''; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'QUEUED', label: 'Queued' },
  { value: 'RUNNING', label: 'Running' },
  { value: 'WAITING_APPROVAL', label: 'Waiting for approval' },
  { value: 'CANCEL_REQUESTED', label: 'Cancelling' },
  { value: 'SUCCEEDED', label: 'Succeeded' },
  { value: 'FAILED', label: 'Failed' },
  { value: 'CANCELLED', label: 'Cancelled' },
]

export function TasksPage() {
  const [status, setStatus] = useState<TaskStatus | ''>('')

  return (
    <Page
      title="Tasks"
      action={
        <Link to="/tasks/new" className="button text-white">
          New task
        </Link>
      }
    >
      <div className="mb-4 flex items-center gap-3">
        <label htmlFor="status" className="font-semibold">
          Status
        </label>
        <select
          id="status"
          className="field min-h-11 w-auto"
          value={status}
          onChange={(event) => setStatus(event.target.value as TaskStatus | '')}
        >
          {FILTERS.map((filter) => (
            <option key={filter.value} value={filter.value}>
              {filter.label}
            </option>
          ))}
        </select>
      </div>
      {/* The key starts a fresh list whenever the filter changes. */}
      <TaskList key={status} status={status || undefined} />
    </Page>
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
        Upload a file and ask a question about it. <Link to="/tasks/new">Create your first task</Link>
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
      <ul className="border-y-2 border-ink bg-white">
        {items.map((task) => (
          <li
            key={task.id}
            className="grid gap-x-6 gap-y-2 px-4 py-3 odd:bg-stripe sm:grid-cols-[1fr_auto] sm:items-center"
          >
            <div className="min-w-0">
              <Link to={`/tasks/${task.id}`} className="line-clamp-2 font-semibold break-words">
                {task.request}
              </Link>
              <p className="text-sm text-muted">
                Created <DateTime value={task.created_at} />
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {task.is_mock && <MockLabel />}
              <StatusBadge status={task.status} />
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-4 space-y-4">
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

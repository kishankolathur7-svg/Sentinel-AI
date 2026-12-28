import { useCallback, useState } from 'react'
import { DateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { usePages } from '../hooks/usePages'
import { useSession } from '../hooks/useSession'
import { api } from '../services/api'
import { canReadAuditLog } from '../services/session'
import type { AuditEvent, AuditEventPage } from '../types/api'

// The actions the API records today. Add new ones here to make them available in the filter.
const ACTIONS = ['document.uploaded', 'task.created']

/** "task.created" becomes "Task created", so new actions are readable without a change here. */
function describe(eventType: string) {
  const words = eventType.replace(/[._]/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function AuditLogPage() {
  const user = useSession()
  return (
    <Page title="Audit log">
      {/* This only saves a pointless request. The API is what protects the data. */}
      {user && canReadAuditLog(user.role) ? (
        <AuditLog />
      ) : (
        <Empty title="Only auditors and admins can open this page">
          Ask an admin if you need to see the audit log.
        </Empty>
      )}
    </Page>
  )
}

function AuditLog() {
  const [action, setAction] = useState('')
  return (
    <>
      <div className="mb-4 flex items-center gap-3">
        <label htmlFor="action" className="font-semibold">
          Action
        </label>
        <select
          id="action"
          className="field min-h-11 w-auto"
          value={action}
          onChange={(event) => setAction(event.target.value)}
        >
          <option value="">All</option>
          {ACTIONS.map((value) => (
            <option key={value} value={value}>
              {describe(value)}
            </option>
          ))}
        </select>
      </div>
      {/* The key starts a fresh list whenever the filter changes. */}
      <EventList key={action} type={action || undefined} />
    </>
  )
}

function EventList({ type }: { type?: string }) {
  const load = useCallback(() => api.listAuditEvents({ type }), [type])
  const { state, reload } = useLoad(load)

  if (state.status === 'loading') return <Loading what="events" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  if (state.data.items.length === 0) {
    return type ? (
      <Empty title="No events with this action">Choose another action to see more events.</Empty>
    ) : (
      <Empty title="No events yet">
        Events appear here when someone uploads a file or creates a task.
      </Empty>
    )
  }
  return <EventTable firstPage={state.data} type={type} />
}

function EventTable({ firstPage, type }: { firstPage: AuditEventPage; type?: string }) {
  const { items, hasMore, loadMore, loadingMore, error } = usePages(firstPage, (cursor) =>
    api.listAuditEvents({ type, cursor }),
  )

  return (
    <>
      {/* Focusable, so that the keyboard can scroll it sideways on a narrow screen. */}
      <div
        role="region"
        aria-label="Audit events"
        tabIndex={0}
        className="overflow-x-auto border-y-2 border-ink bg-white"
      >
        <table className="w-full min-w-3xl text-left">
          <thead className="border-b border-ink">
            <tr>
              {['Time', 'Action', 'User id', 'Item'].map((heading) => (
                <th key={heading} scope="col" className="px-4 py-3 font-semibold">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {items.map((event) => (
              <tr key={event.id} className="align-top odd:bg-stripe">
                <td className="px-4 py-3 whitespace-nowrap">
                  <DateTime value={event.created_at} />
                </td>
                <td className="px-4 py-3 font-semibold whitespace-nowrap">{describe(event.event_type)}</td>
                <td className="px-4 py-3 text-sm break-all">{event.actor_id ?? 'System'}</td>
                <td className="px-4 py-3 text-sm break-all">{describeItem(event)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-4 space-y-4">
        {error && <ErrorMessage error={error} />}
        {hasMore && (
          <button
            type="button"
            className="button-quiet"
            aria-disabled={loadingMore}
            onClick={loadMore}
          >
            {loadingMore ? 'Loading…' : 'Show more events'}
          </button>
        )}
      </div>
    </>
  )
}

function describeItem(event: AuditEvent) {
  if (event.task_id) return `Task ${event.task_id}`
  if (event.document_id) return `Document ${event.document_id}`
  return 'None'
}

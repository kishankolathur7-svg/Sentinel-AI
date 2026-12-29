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
    <Page
      title="Audit log"
      intro="Who uploaded a file or created a task, newest first. Nobody can change or delete these events."
    >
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
      <div className="mb-5 flex items-center gap-3">
        <label htmlFor="action" className="font-semibold">
          Action
        </label>
        <select
          id="action"
          className="field min-h-12 w-auto"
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

const CELL = 'block py-0.5 lg:table-cell lg:py-4 lg:pr-7'

function EventTable({ firstPage, type }: { firstPage: AuditEventPage; type?: string }) {
  const { items, hasMore, loadMore, loadingMore, error } = usePages(firstPage, (cursor) =>
    api.listAuditEvents({ type, cursor }),
  )

  return (
    <>
      {/* On narrow screens each row becomes a small block. The roles keep it a table for screen readers. */}
      <div className="bg-ink px-[clamp(1.1rem,2.6vw,2.25rem)] py-3 text-white">
        <table role="table" className="block w-full text-left lg:table">
          <thead role="rowgroup" className="sr-only text-soft lg:not-sr-only lg:table-header-group">
            <tr role="row">
              {['Time', 'Action', 'User id', 'Item'].map((heading) => (
                <th key={heading} role="columnheader" scope="col" className="py-3 pr-7 font-semibold">
                  {heading}
                </th>
              ))}
            </tr>
          </thead>
          <tbody role="rowgroup" className="block lg:table-row-group">
            {items.map((event) => (
              <tr
                key={event.id}
                role="row"
                className="block border-white/25 py-4 not-first:border-t lg:table-row lg:border-t lg:align-baseline"
              >
                <td role="cell" className={`${CELL} text-soft whitespace-nowrap`}>
                  <DateTime value={event.created_at} />
                </td>
                <td role="cell" className={`${CELL} font-sign text-[1.75rem] leading-none font-bold lg:whitespace-nowrap`}>
                  {describe(event.event_type)}
                </td>
                <td role="cell" className={`${CELL} text-base break-all`}>
                  {event.actor_id ?? 'System'}
                </td>
                <td role="cell" className={`${CELL} text-base break-all text-soft`}>
                  {describeItem(event)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-5 space-y-4">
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

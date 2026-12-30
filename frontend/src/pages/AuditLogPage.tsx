import { useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'
import { DateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { usePages } from '../hooks/usePages'
import { useSession } from '../hooks/useSession'
import { api, type AuditFilters } from '../services/api'
import { canReadAuditLog } from '../services/session'
import type { AuditEvent, AuditEventPage } from '../types/api'

// The actions the API records today. Add new ones here to make them available in the filter.
const ACTIONS = [
  'document.uploaded',
  'document.processed',
  'document.failed',
  'document.deleted',
  'task.created',
  'task.started',
  'task.succeeded',
  'task.failed',
  'safety.input_passed',
  'safety.input_blocked',
  'safety.output_blocked',
  'safety.document_privacy_passed',
  'safety.document_blocked',
  'role.changed',
]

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
      intro="What people and the system did, newest first. Nobody can change or delete these events."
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

/** Midnight at the start of a day, in the reader's own time zone. */
function startOf(day: string, plusDays = 0) {
  // While someone types a year, the browser already sends years such as 0002.
  if (day < '2000') return undefined
  const date = new Date(`${day}T00:00`)
  date.setDate(date.getDate() + plusDays)
  return date.toISOString()
}

function AuditLog() {
  const [action, setAction] = useState('')
  const [firstDay, setFirstDay] = useState('')
  const [lastDay, setLastDay] = useState('')
  // Links on the dashboard open this page with an id: /audit?search=...
  const [link] = useSearchParams()
  const [typed, setTyped] = useState(link.get('search') ?? '')
  const [search, setSearch] = useState(typed)
  const [problem, setProblem] = useState('')
  const searchInput = useRef<HTMLInputElement>(null)

  function handleSearch(event: FormEvent) {
    event.preventDefault()
    const id = typed.trim()
    if (id && !/^[0-9A-Za-z-]{1,100}$/.test(id)) {
      setProblem('Paste one complete id, without spaces or other signs.')
      searchInput.current?.focus()
      return
    }
    setProblem('')
    setSearch(id)
  }

  function clear() {
    for (const reset of [setAction, setFirstDay, setLastDay, setTyped, setSearch, setProblem]) reset('')
    searchInput.current?.focus()
  }

  const filters: AuditFilters = {
    type: action || undefined,
    search: search || undefined,
    from: startOf(firstDay),
    to: startOf(lastDay, 1),
  }
  const filtered = Object.values(filters).some(Boolean)

  return (
    <>
      <form
        role="search"
        aria-label="Audit log"
        noValidate
        onSubmit={handleSearch}
        className="mb-7 grid gap-x-4 gap-y-5 sm:grid-cols-2 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1fr)]"
      >
        <div className="sm:col-span-2 xl:col-span-3">
          <label htmlFor="search" className="label">
            Find an id
          </label>
          <p id="search-hint" className="hint">
            Paste the complete id of a person, task or file, or the trace id from an error message.
          </p>
          <div className="flex flex-wrap gap-2.5">
            <input
              ref={searchInput}
              id="search"
              type="search"
              autoComplete="off"
              spellCheck={false}
              className="field min-h-12 min-w-0 flex-[1_1_16rem]"
              aria-describedby="search-hint search-error"
              aria-invalid={problem !== ''}
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
            />
            <button type="submit" className="button">
              Search
            </button>
          </div>
          <p id="search-error" className="field-error">
            {problem}
          </p>
        </div>
        <div className="sm:col-span-2 xl:col-span-1">
          <label htmlFor="action" className="label">
            Action
          </label>
          <select
            id="action"
            className="field min-h-12"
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
        <DayField id="from" label="From" value={firstDay} onChange={setFirstDay} />
        <DayField id="to" label="Up to and including" value={lastDay} onChange={setLastDay} />
      </form>
      {/* The key starts a fresh list whenever the filter changes. */}
      <EventList
        key={JSON.stringify(filters)}
        filters={filters}
        onClear={filtered ? clear : undefined}
      />
    </>
  )
}

interface DayFieldProps {
  id: string
  label: string
  value: string
  onChange: (day: string) => void
}

function DayField({ id, label, value, onChange }: DayFieldProps) {
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="label">
        {label}
      </label>
      <input
        id={id}
        type="date"
        min="2000-01-01"
        max="9999-12-30"
        className="field min-h-12"
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  )
}

function EventList({ filters, onClear }: { filters: AuditFilters; onClear?: () => void }) {
  // The parent gives this component a new key for other filters, so these never change.
  const [load] = useState(() => () => api.listAuditEvents(filters))
  const { state, reload } = useLoad(load)
  const clearButton = onClear && (
    <button type="button" className="button-quiet" onClick={onClear}>
      Clear all filters
    </button>
  )

  if (state.status === 'loading') return <Loading what="events" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  if (state.data.items.length === 0) {
    return onClear ? (
      <Empty title="No events match">
        <p className="mb-4">Choose another action or time, or check the id.</p>
        {clearButton}
      </Empty>
    ) : (
      <Empty title="No events yet">
        Events appear here when someone uploads a file or creates a task.
      </Empty>
    )
  }
  return (
    <>
      {clearButton && <div className="mb-5">{clearButton}</div>}
      <EventTable firstPage={state.data} filters={filters} />
    </>
  )
}

const CELL = 'block py-0.5 lg:table-cell lg:py-4 lg:pr-7'

function EventTable({ firstPage, filters }: { firstPage: AuditEventPage; filters: AuditFilters }) {
  const { items, hasMore, loadMore, loadingMore, error } = usePages(firstPage, (cursor) =>
    api.listAuditEvents({ ...filters, cursor }),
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

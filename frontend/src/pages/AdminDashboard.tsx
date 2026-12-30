import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { Bars } from '../components/Bars'
import { ShortDateTime } from '../components/DateTime'
import { Empty, ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { usePages } from '../hooks/usePages'
import { api } from '../services/api'
import { daysAgo, weekday, weekStart } from '../services/days'
import { ROLES } from '../services/session'
import type { AdminOverview, DocumentStatus, Person, PersonPage, Role } from '../types/api'

const A_ROLE: Record<Role, string> = { user: 'a user', auditor: 'an auditor', admin: 'an admin' }

const FILES: Record<DocumentStatus, string> = {
  READY: 'Ready for the AI',
  FAILED: 'Could not be read',
  UNREAD: 'Not read yet',
}

async function load() {
  const from = weekStart()
  const [overview, people] = await Promise.all([
    api.getAdminOverview(from),
    api.listPeople({ from }),
  ])
  return { from, overview, people }
}

export function AdminDashboard() {
  const { state, reload } = useLoad(load)
  return (
    <Page
      title="Admin dashboard"
      intro="Who can use the website, and is everything running?"
      action={
        <Link to="/audit" className="button">
          Open the audit log
        </Link>
      }
    >
      {state.status === 'loading' && <Loading what="the dashboard" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && (
        <div className="space-y-16">
          <Setup system={state.data.overview.system} />
          <Roles {...state.data} onChange={reload} />
          <Work overview={state.data.overview} />
        </div>
      )}
    </Page>
  )
}

function Setup({ system }: { system: AdminOverview['system'] }) {
  const inDatabase = system.storage === 'postgres'
  const stops = [
    { name: 'Website', text: 'Running', done: true },
    {
      name: 'Database',
      text: inDatabase ? 'Connected' : 'Not connected. Everything is lost after a restart.',
      done: inDatabase,
    },
    {
      name: 'Real AI',
      text: system.ai_model ?? 'Not connected. Answers are pretend.',
      done: system.ai_model !== null,
    },
    {
      name: 'Test logins',
      text: system.dev_login_enabled ? 'Still on. Switch them off.' : 'Off',
      done: !system.dev_login_enabled,
    },
  ]
  const toDo = stops.filter((stop) => !stop.done).length
  return (
    <section aria-labelledby="setup">
      <h2 id="setup">
        {toDo === 0
          ? 'Everything is ready for real people'
          : `${toDo} ${toDo === 1 ? 'thing' : 'things'} to do before real people use it`}
      </h2>
      <ul className="setup mt-7.5">
        {stops.map(({ name, text, done }) => (
          <li key={name} className={done ? undefined : 'to-do'}>
            <strong className="block text-[1.1875rem]">{name}</strong>
            <span className="mt-0.5 block wrap-anywhere">{text}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

interface RolesProps {
  from: string
  overview: AdminOverview
  people: PersonPage
  /** Called after a role was saved. */
  onChange: () => void
}

function Roles({ from, overview, people, onChange }: RolesProps) {
  const [message, setMessage] = useState('')
  // The list keeps what was loaded, so roles that were changed here are remembered on top of it.
  const [changed, setChanged] = useState<Record<string, Role>>({})
  const waiting = new Set(overview.waiting.map((person) => person.email))

  async function save(email: string, role: Role, name = email) {
    setMessage('')
    await api.setRole(email, role)
    setChanged((roles) => ({ ...roles, [toKey(email)]: role }))
    setMessage(`Saved. ${name} is ${A_ROLE[role]} from the next login.`)
    onChange()
  }

  /** A role that still waits, for example for a confirmed email, does not work yet. */
  function currentRole({ email, role }: Person) {
    const key = toKey(email ?? '')
    return waiting.has(key) ? role : (changed[key] ?? role)
  }

  return (
    <div className="grid grid-cols-1 items-start gap-x-12 gap-y-11 min-[69rem]:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)]">
      <People
        from={from}
        total={overview.people}
        firstPage={people}
        message={message}
        currentRole={currentRole}
        onSave={save}
      />
      <GiveRole waiting={overview.waiting} onSave={save} />
    </div>
  )
}

/** Emails are compared the way the database keeps them. */
const toKey = (email: string) => email.trim().toLowerCase()

type SaveRole = (email: string, role: Role, name?: string) => Promise<void>

interface PeopleProps {
  from: string
  total: number
  firstPage: PersonPage
  message: string
  currentRole: (person: Person) => Role
  onSave: SaveRole
}

const HEAD = 'pr-5 pb-2.5 text-left text-base font-semibold text-muted last:pr-0'
const CELL = 'border-t-2 border-ink py-3 pr-5 text-left font-normal last:pr-0'

function People({ from, total, firstPage, message, currentRole, onSave }: PeopleProps) {
  const { items, hasMore, loadMore, loadingMore, error } = usePages(firstPage, (cursor) =>
    api.listPeople({ from, cursor }),
  )
  return (
    <section aria-labelledby="people">
      <div className="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
        <h2 id="people">{total === 1 ? '1 person' : `${total.toLocaleString()} people`}</h2>
        <p role="status" className="font-bold wrap-anywhere">
          {message}
        </p>
      </div>
      {items.length === 0 ? (
        <Empty title="No accounts yet">People appear here after they sign up.</Empty>
      ) : (
        <div className="-m-1 overflow-x-auto p-1">
          <table aria-labelledby="people" className="w-full min-w-140 table-fixed">
            <thead>
              <tr>
                <th scope="col" className={`${HEAD} w-[34%]`}>
                  Person
                </th>
                <th scope="col" className={`${HEAD} w-[26%]`}>
                  Role
                </th>
                <th scope="col" className={`${HEAD} w-[27%]`}>
                  Last login
                </th>
                <th scope="col" className={`${HEAD} w-[13%]`}>
                  Tasks this week
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((person) => (
                <tr key={person.id}>
                  <th scope="row" className={CELL}>
                    <strong className="block text-[1.1875rem] leading-tight wrap-anywhere">
                      {nameOf(person)}
                    </strong>
                    {person.name && (
                      <span className="text-base wrap-anywhere text-muted">{person.email}</span>
                    )}
                  </th>
                  <td className={CELL}>
                    {person.is_you || !person.email ? (
                      <>
                        {ROLES[person.role]}
                        {person.is_you && ' (you)'}
                      </>
                    ) : (
                      <RolePicker
                        name={nameOf(person)}
                        email={person.email}
                        role={currentRole(person)}
                        onSave={onSave}
                      />
                    )}
                  </td>
                  <td className={CELL}>
                    {person.last_login_at ? <ShortDateTime value={person.last_login_at} /> : 'Never'}
                  </td>
                  <td className={CELL}>{person.tasks.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {error && (
        <div className="mt-4">
          <ErrorMessage error={error} />
        </div>
      )}
      {hasMore && (
        <button
          type="button"
          className="button-quiet mt-5"
          aria-disabled={loadingMore}
          onClick={loadMore}
        >
          {loadingMore ? 'Loading…' : 'Show more people'}
        </button>
      )}
    </section>
  )
}

const nameOf = (person: Person) => person.name ?? person.email ?? 'No name'

/** Runs one action at a time and remembers what went wrong. */
function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  async function run(action: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (cause) {
      setError(cause as Error)
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run, clearError: () => setError(null) }
}

interface RolePickerProps {
  name: string
  email: string
  role: Role
  onSave: SaveRole
}

/** Needs a second click, because the arrow keys alone already choose another role. */
function RolePicker({ name, email, role, onSave }: RolePickerProps) {
  const [picked, setPicked] = useState<Role | null>(null)
  const { busy, error, run, clearError } = useAction()

  function choose(next: Role | null) {
    clearError()
    setPicked(next === role ? null : next)
  }

  return (
    <>
      <select
        aria-label={`Role of ${name}`}
        className="field min-h-12 px-3 py-0"
        value={picked ?? role}
        disabled={busy}
        onChange={(event) => choose(event.target.value as Role)}
      >
        <RoleOptions roles={['user', 'auditor', 'admin']} />
      </select>
      {picked && (
        <div className="mt-2 flex flex-wrap gap-2">
          <button
            type="button"
            className="button min-h-11 px-4"
            aria-label={`Save: ${name} becomes ${A_ROLE[picked]}`}
            aria-disabled={busy}
            onClick={() =>
              run(async () => {
                await onSave(email, picked, name)
                setPicked(null)
              })
            }
          >
            Save
          </button>
          <button
            type="button"
            className="button-quiet min-h-11 px-4"
            aria-label={`Cancel: ${name} stays ${A_ROLE[role]}`}
            onClick={() => choose(null)}
          >
            Cancel
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="field-error">
          {error.message}
        </p>
      )}
    </>
  )
}

function RoleOptions({ roles }: { roles: Role[] }) {
  return roles.map((role) => (
    <option key={role} value={role}>
      {ROLES[role]}
    </option>
  ))
}

function GiveRole({ waiting, onSave }: { waiting: AdminOverview['waiting']; onSave: SaveRole }) {
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<Role>('auditor')
  const { busy, error, run } = useAction()

  function add(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      await onSave(email.trim(), role)
      setEmail('')
    })
  }

  return (
    <section aria-labelledby="give" className="bg-white p-[clamp(1.25rem,2.4vw,1.875rem)]">
      <h2 id="give">Give someone a role</h2>
      <form onSubmit={add} className="mt-5 space-y-4">
        <div>
          <label htmlFor="email" className="label">
            Email
          </label>
          <input
            id="email"
            type="email"
            required
            autoComplete="off"
            className="field min-h-12 px-3"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </div>
        <div>
          <label htmlFor="role" className="label">
            Role
          </label>
          <select
            id="role"
            className="field min-h-12 px-3 py-0"
            value={role}
            onChange={(event) => setRole(event.target.value as Role)}
          >
            <RoleOptions roles={['auditor', 'admin']} />
          </select>
        </div>
        <button type="submit" className="button w-full" aria-disabled={busy}>
          {busy ? 'Saving…' : 'Add'}
        </button>
        {error && (
          <p role="alert" className="field-error">
            {error.message}
          </p>
        )}
      </form>
      {waiting.length > 0 && (
        <>
          <h3 id="waiting" className="mt-7.5 font-sans text-[1.0625rem] font-bold">
            Has a role, but it does not work yet
          </h3>
          <ul aria-labelledby="waiting" className="mt-2">
            {waiting.map((person) => (
              <li
                key={person.email}
                className="flex flex-wrap items-center justify-between gap-x-4 border-t-2 border-ink py-2.5"
              >
                <div className="min-w-0 wrap-anywhere">
                  {person.email}
                  <span className="block text-base text-muted">
                    {ROLES[person.role]},{' '}
                    {person.has_account ? 'email not confirmed yet' : 'no account yet'}
                  </span>
                </div>
                <button
                  type="button"
                  className="min-h-11 cursor-pointer font-bold underline underline-offset-4 hover:opacity-85"
                  aria-label={`Remove the role of ${person.email}`}
                  onClick={() => run(() => onSave(person.email, 'user'))}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function Work({ overview }: { overview: AdminOverview }) {
  const days = overview.tasks_per_day
  const tasks = days.reduce((sum, count) => sum + count, 0)
  const most = Math.max(...days, 1)
  const files = (Object.keys(FILES) as DocumentStatus[])
    .map((status) => ({ name: FILES[status], count: overview.documents[status] ?? 0 }))
    .filter((row) => row.count > 0)
  const total = files.reduce((sum, row) => sum + row.count, 0)

  return (
    <div className="grid grid-cols-1 items-start gap-x-14 gap-y-11 min-[54rem]:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <section aria-labelledby="work">
        <h2 id="work">
          {tasks.toLocaleString()} {tasks === 1 ? 'task' : 'tasks'} in the last 7 days
        </h2>
        <ul aria-label="Tasks each day" className="mt-6 flex">
          {days.map((count, index) => {
            const ago = days.length - 1 - index
            return (
              <li key={ago} className="flex flex-1 flex-col items-center justify-end">
                <strong className="order-1">{count.toLocaleString()}</strong>
                <span
                  aria-hidden="true"
                  className="order-2 mt-1.5 w-6 rounded-t-sm bg-ink"
                  style={{ height: `${(count / most) * 11}rem` }}
                />
                <span className="order-3 self-stretch border-t-2 border-ink pt-2 text-center text-base">
                  {ago === 0 ? 'Today' : weekday(daysAgo(ago))}
                </span>
              </li>
            )
          })}
        </ul>
      </section>
      <section aria-labelledby="files">
        <h2 id="files">
          {total.toLocaleString()} {total === 1 ? 'file' : 'files'}
        </h2>
        {files.length > 0 ? (
          <Bars label="Files by status" rows={files} />
        ) : (
          <p className="mt-4">Nobody has added a file yet.</p>
        )}
      </section>
    </div>
  )
}

import { useRef, useState, type FormEvent, type RefObject } from 'react'
import { Card, DayBars, Donut, Face, Numbers, ToDo, type ToDoItem } from '../components/Cards'
import { ShortDateTime } from '../components/DateTime'
import { ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { usePages } from '../hooks/usePages'
import { api } from '../services/api'
import { weekStart } from '../services/days'
import { fileParts, sum } from '../services/numbers'
import { ROLES } from '../services/session'
import type { AdminOverview, Person, PersonPage, Role, WaitingRole } from '../types/api'

const A_ROLE: Record<Role, string> = { user: 'a user', auditor: 'an auditor', admin: 'an admin' }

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
  const email = useRef<HTMLInputElement>(null)
  return (
    <Page
      title="Admin dashboard"
      intro="Who can use the website, and is everything running?"
      action={
        <button type="button" className="button" onClick={() => email.current?.focus()}>
          Give someone a role
        </button>
      }
    >
      {state.status === 'loading' && <Loading what="the dashboard" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && <Cards {...state.data} email={email} onChange={reload} />}
    </Page>
  )
}

interface CardsProps {
  from: string
  overview: AdminOverview
  people: PersonPage
  /** The field to give someone a role. The button on top of the page jumps to it. */
  email: RefObject<HTMLInputElement | null>
  /** Called after a role was saved. */
  onChange: () => void
}

function Cards({ from, overview, people, email, onChange }: CardsProps) {
  const [message, setMessage] = useState('')
  // The list keeps what was loaded, so roles that were changed here are remembered on top of it.
  const [changed, setChanged] = useState<Record<string, Role>>({})
  const waiting = new Set(overview.waiting.map((person) => person.email))

  async function save(email: string, role: Role, name = email) {
    setMessage('')
    await api.setRole(email, role)
    setChanged((roles) => ({ ...roles, [toKey(email)]: role }))
    setMessage(
      role === 'user' && waiting.has(toKey(email))
        ? `Saved. ${name} has no role any more.`
        : `Saved. ${name} is ${A_ROLE[role]} from the next login.`,
    )
    onChange()
  }

  /** A role that still waits, for example for a confirmed email, does not work yet. */
  function currentRole({ email, role }: Person) {
    const key = toKey(email ?? '')
    return waiting.has(key) ? role : (changed[key] ?? role)
  }

  const toDo = [...setupToDo(overview.system), ...overview.waiting.map((p) => roleToDo(p, save))]
  const days = overview.tasks_per_day
  const files = overview.documents
  return (
    <div className="cards">
      <Numbers
        items={[
          {
            icon: toDo.length > 0 ? 'attention' : 'yes',
            count: toDo.length,
            name: 'To do',
            text: toDo.length > 0 ? 'Before real people use it' : 'Ready for real people',
            act: toDo.length > 0,
          },
          {
            icon: 'people',
            count: overview.people,
            name: 'People',
            text: `${overview.logged_in_today.toLocaleString()} logged in today`,
          },
          {
            icon: 'tasks',
            count: sum(days),
            name: 'Tasks in 7 days',
            text: `${days[days.length - 1].toLocaleString()} of them today`,
          },
          {
            icon: 'files',
            count: sum(Object.values(files)),
            name: 'Files',
            text: `${(files.FAILED ?? 0).toLocaleString()} could not be read`,
          },
        ]}
      />
      <div className="cards wide-first">
        <Card title="Tasks each day">
          <DayBars counts={days} />
        </Card>
        <Card title="Files">
          <Donut
            label="Files by status"
            parts={fileParts(files)}
            empty="Nobody has added a file yet."
          />
        </Card>
      </div>
      <div className="cards wide-last">
        <LastLogins logins={overview.latest_logins} />
        <ToDo items={toDo} done="Everything is ready for real people." />
      </div>
      <People
        from={from}
        firstPage={people}
        message={message}
        currentRole={currentRole}
        onSave={save}
      />
      <GiveRole email={email} onSave={save} />
    </div>
  )
}

/** What is still missing before real people can use the website. */
function setupToDo(system: AdminOverview['system']): ToDoItem[] {
  const items: ToDoItem[] = []
  if (system.storage === 'memory') {
    items.push({
      id: 'database',
      title: 'Connect the database',
      text: 'Everything is lost after a restart.',
    })
  }
  if (system.ai_model === null) {
    items.push({ id: 'ai', title: 'Connect a real AI', text: 'Answers are pretend until then.' })
  }
  if (system.dev_login_enabled) {
    items.push({
      id: 'logins',
      title: 'Switch off the test logins',
      text: 'Anyone could log in with them.',
    })
  }
  return items
}

const roleToDo = (person: WaitingRole, onSave: SaveRole): ToDoItem => ({
  id: person.email,
  title: person.has_account
    ? `Ask ${person.email} to confirm the email`
    : `Ask ${person.email} to sign up`,
  text: `${ROLES[person.role]}, ${person.has_account ? 'email not confirmed yet' : 'no account yet'}`,
  action: <RemoveRole email={person.email} onSave={onSave} />,
})

function RemoveRole({ email, onSave }: { email: string; onSave: SaveRole }) {
  const { busy, error, run } = useAction()
  return (
    <div>
      <button
        type="button"
        className="button-quiet min-h-11 px-4"
        aria-label={`Remove the role of ${email}`}
        aria-disabled={busy}
        onClick={() => run(() => onSave(email, 'user'))}
      >
        Remove
      </button>
      {error && (
        <p role="alert" className="field-error">
          {error.message}
        </p>
      )}
    </div>
  )
}

function LastLogins({ logins }: { logins: AdminOverview['latest_logins'] }) {
  return (
    <Card title="Last logins">
      {logins.length === 0 ? (
        <p className="mt-4">Nobody with an account has logged in yet.</p>
      ) : (
        <ul className="mt-3">
          {logins.map(({ id, name, last_login_at }) => (
            <li key={id} className="flex items-center gap-3.5 py-2.25">
              <Face name={name} />
              <strong className="min-w-0 wrap-anywhere">{name}</strong>
              <span className="ml-auto text-right text-muted">
                <ShortDateTime value={last_login_at} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

/** Emails are compared the way the database keeps them. */
const toKey = (email: string) => email.trim().toLowerCase()

type SaveRole = (email: string, role: Role, name?: string) => Promise<void>

interface PeopleProps {
  from: string
  firstPage: PersonPage
  message: string
  currentRole: (person: Person) => Role
  onSave: SaveRole
}

const HEAD = 'pr-5 pb-2.5 text-left text-base font-semibold text-muted last:pr-0 last:text-right'
const CELL = 'border-t-2 border-ink py-3 pr-5 text-left font-normal last:pr-0 last:text-right'

function People({ from, firstPage, message, currentRole, onSave }: PeopleProps) {
  const { items, hasMore, loadMore, loadingMore, error } = usePages(firstPage, (cursor) =>
    api.listPeople({ from, cursor }),
  )
  return (
    <Card
      title="People"
      action={
        <p role="status" className="font-bold wrap-anywhere">
          {message}
        </p>
      }
    >
      {items.length === 0 ? (
        <p className="mt-4">No accounts yet. People appear here after they sign up.</p>
      ) : (
        <div className="-mx-1 mt-3.5 -mb-1 overflow-x-auto p-1">
          <table aria-label="People" className="w-full min-w-160 table-fixed">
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
                  Tasks in 7 days
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((person) => (
                <tr key={person.id}>
                  <th scope="row" className={CELL}>
                    <span className="flex items-center gap-3.5">
                      <Face name={nameOf(person)} />
                      <span className="min-w-0 wrap-anywhere">
                        <strong className="block text-[1.1875rem] leading-tight">
                          {nameOf(person)}
                        </strong>
                        {person.name && (
                          <span className="text-base text-muted">{person.email}</span>
                        )}
                      </span>
                    </span>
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
          className="button-quiet mt-5 self-start"
          aria-disabled={loadingMore}
          onClick={loadMore}
        >
          {loadingMore ? 'Loading…' : 'Show more people'}
        </button>
      )}
    </Card>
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

interface GiveRoleProps {
  email: RefObject<HTMLInputElement | null>
  onSave: SaveRole
}

function GiveRole({ email: field, onSave }: GiveRoleProps) {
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
    <Card title="Give someone a role">
      <p className="mt-2 max-w-prose">
        They do not need an account yet. The role works from their next login.
      </p>
      <form onSubmit={add} className="mt-4 flex flex-wrap items-end gap-4">
        <div className="flex-[1_1_18rem]">
          <label htmlFor="email" className="label">
            Email
          </label>
          <input
            ref={field}
            id="email"
            type="email"
            required
            autoComplete="off"
            className="field min-h-12 px-3"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </div>
        <div className="flex-[0_1_12rem]">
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
        <button type="submit" className="button" aria-disabled={busy}>
          {busy ? 'Saving…' : 'Add'}
        </button>
      </form>
      {error && (
        <p role="alert" className="field-error">
          {error.message}
        </p>
      )}
    </Card>
  )
}

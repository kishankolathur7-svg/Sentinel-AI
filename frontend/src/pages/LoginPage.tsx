import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router'
import { ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { useSession } from '../hooks/useSession'
import { api } from '../services/api'
import { session } from '../services/session'
import type { DevUserName } from '../types/api'

const DEV_USERS: { username: DevUserName; label: string }[] = [
  { username: 'alice', label: 'Alice' },
  { username: 'bob', label: 'Bob' },
  { username: 'auditor', label: 'Auditor' },
  { username: 'admin', label: 'Admin' },
]

export function LoginPage() {
  const user = useSession()
  if (user) return <Navigate to="/tasks" replace />

  return (
    <main className="mx-auto max-w-md px-4 py-12">
      <p className="mb-1 font-semibold text-muted">Sentinel AI</p>
      <Page title="Log in">
        {session.wasEndedByServer() && (
          <p role="status" className="mb-6 border-l-4 border-wait bg-wait-soft p-4">
            Your login has ended. Log in again to continue.
          </p>
        )}
        <form onSubmit={(event) => event.preventDefault()}>
          <fieldset disabled className="space-y-4">
            <legend className="mb-4 text-muted">
              Email login is not connected yet. It will work once Supabase is set up.
            </legend>
            <div>
              <label htmlFor="email" className="label">
                Email
              </label>
              <input id="email" type="email" autoComplete="username" className="field" />
            </div>
            <div>
              <label htmlFor="password" className="label">
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                className="field"
              />
            </div>
          </fieldset>
        </form>
        <DevLogin />
      </Page>
    </main>
  )
}

function DevLogin() {
  const { state, reload } = useLoad(api.getHealth)
  const [username, setUsername] = useState<DevUserName>('alice')
  const [error, setError] = useState<Error | null>(null)
  const [sending, setSending] = useState(false)

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    if (sending) return
    setSending(true)
    setError(null)
    try {
      const login = await api.devLogin(username)
      const label = DEV_USERS.find((user) => user.username === login.username)?.label
      session.set({
        accessToken: login.access_token,
        name: label ?? login.username,
        role: login.role,
      })
    } catch (cause) {
      setError(cause as Error)
      setSending(false)
    }
  }

  return (
    <section aria-labelledby="dev-login" className="mt-10 border-t border-line pt-6">
      <h2 id="dev-login">Development login</h2>
      {state.status === 'loading' && <Loading what="login options" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && !state.data.dev_login_enabled && (
        <p className="mt-2">Development login is turned off on this server.</p>
      )}
      {state.status === 'ready' && state.data.dev_login_enabled && (
        <form onSubmit={handleSubmit} className="mt-2 space-y-4">
          <p>For testing on your own computer. These are made-up people, so no password is needed.</p>
          <div>
            <label htmlFor="dev-user" className="label">
              Log in as
            </label>
            <select
              id="dev-user"
              className="field min-h-11"
              value={username}
              onChange={(event) => setUsername(event.target.value as DevUserName)}
            >
              {DEV_USERS.map((user) => (
                <option key={user.username} value={user.username}>
                  {user.label}
                </option>
              ))}
            </select>
          </div>
          {error && <ErrorMessage error={error} />}
          <button type="submit" className="button w-full" aria-disabled={sending}>
            {sending ? 'Logging in…' : 'Log in'}
          </button>
        </form>
      )}
    </section>
  )
}

import { useState, type FormEvent } from 'react'
import { Link, Navigate } from 'react-router'
import { ErrorMessage, Loading } from '../components/Feedback'
import { Logo } from '../components/Logo'
import { Page } from '../components/Page'
import { GitHubIcon, GoogleIcon } from '../components/ProviderIcons'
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
  if (user) return <Navigate to="/" replace />

  return (
    <div className="grid min-h-screen bg-white md:grid-cols-2">
      <main className="flex flex-col px-[clamp(1.25rem,5vw,4.5rem)] pt-4 pb-12">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1">
          <Link to="/" className="py-2.5 no-underline">
            <Logo />
          </Link>
          <Link to="/" className="py-2.5">
            Back to home
          </Link>
        </div>
        <div className="m-auto w-full max-w-105 pt-5">
          <Page title="Log in">
            {session.wasEndedByServer() && (
              <p role="status" className="mb-6 border-2 border-ink p-4 font-semibold">
                Your login has ended. Log in again to continue.
              </p>
            )}
            <DevLogin />
            <RealLogin />
          </Page>
        </div>
      </main>
      <NextStop />
    </div>
  )
}

/** The login for real people. Everything is switched off until Supabase login is connected. */
function RealLogin() {
  return (
    <form onSubmit={(event) => event.preventDefault()} className="mt-8">
      <fieldset disabled aria-describedby="real-login-note" className="space-y-3.5">
        <legend className="sr-only">Log in with your own account</legend>
        <p id="real-login-note" className="text-muted">
          Google, GitHub and email login are not connected yet.
        </p>
        <button type="button" className="button-quiet w-full gap-3">
          <GoogleIcon />
          Continue with Google
        </button>
        <button type="button" className="button w-full gap-3">
          <GitHubIcon />
          Continue with GitHub
        </button>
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
          <input id="password" type="password" autoComplete="current-password" className="field" />
        </div>
        <button type="submit" className="button w-full border-signal bg-signal">
          Log in with email
        </button>
      </fieldset>
    </form>
  )
}

/** Decoration, so it is hidden from screen readers and on narrow screens. */
function NextStop() {
  return (
    <div
      aria-hidden="true"
      className="sticky top-0 hidden h-screen flex-col items-center justify-end overflow-hidden bg-ink p-12 text-white md:flex"
    >
      <svg
        viewBox="0 0 640 860"
        preserveAspectRatio="xMidYMax slice"
        className="absolute inset-0 size-full fill-none stroke-white"
      >
        <path d="M170 -20V330L330 490V900" strokeWidth="18" />
        <circle cx="330" cy="690" r="250" className="fill-signal stroke-none" />
        <circle cx="170" cy="150" r="22" strokeWidth="12" className="fill-ink" />
        <circle cx="170" cy="290" r="22" strokeWidth="12" className="fill-ink" />
      </svg>
      <p className="relative pb-1 text-center font-sign text-[clamp(4rem,7.8vw,6.5rem)] leading-[0.86] font-extrabold tracking-[-0.015em]">
        Next stop:
        <br />
        your work
      </p>
    </div>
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
    <section aria-labelledby="dev-login" className="bg-ground p-5">
      <h2 id="dev-login">Development login</h2>
      {state.status === 'loading' && <Loading what="login options" />}
      {state.status === 'error' && <ErrorMessage error={state.error} onRetry={reload} />}
      {state.status === 'ready' && !state.data.dev_login_enabled && (
        <p className="mt-2">Development login is turned off on this server.</p>
      )}
      {state.status === 'ready' && state.data.dev_login_enabled && (
        <form onSubmit={handleSubmit} className="mt-2 space-y-3.5">
          <p>For testing on your own computer. These people are made up, so no password is needed.</p>
          <div>
            <label htmlFor="dev-user" className="label">
              Log in as
            </label>
            <select
              id="dev-user"
              className="field min-h-12"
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

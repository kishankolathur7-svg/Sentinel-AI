import { useCallback, useState, type FormEvent } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router'
import { ErrorMessage, Loading } from '../components/Feedback'
import { Logo } from '../components/Logo'
import { Page } from '../components/Page'
import { GitHubIcon, GoogleIcon } from '../components/ProviderIcons'
import { useLoad } from '../hooks/useLoad'
import { useSession } from '../hooks/useSession'
import { api } from '../services/api'
import { getLoginAddress, prepareLogin, type LoginOptions, type Provider } from '../services/auth'
import { session } from '../services/session'
import type { AuthService, DevUserName } from '../types/api'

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
            <LoginChoices />
          </Page>
        </div>
      </main>
      <NextStop />
    </div>
  )
}

function LoginChoices() {
  // Google and GitHub send people back here with a code, or with an error.
  const [search] = useSearchParams()
  const code = search.get('code')
  const refused = search.get('error')

  const load = useCallback(async () => {
    const { dev_login_enabled, auth } = await api.getHealth()
    return { dev_login_enabled, auth, login: auth && (await prepareLogin(auth, code)) }
  }, [code])
  const { state, reload } = useLoad(load)

  if (state.status === 'loading') {
    return code ? <p role="status">Logging you in…</p> : <Loading what="login options" />
  }
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />

  const { dev_login_enabled, auth, login } = state.data
  const failed = refused || login?.failed
  return (
    <>
      {failed && (
        <div className="mb-6">
          <ErrorMessage
            error={
              new Error(
                refused === 'access_denied'
                  ? 'The login was cancelled. Choose how you want to log in.'
                  : 'The login did not work. Try again.',
              )
            }
          />
        </div>
      )}
      {dev_login_enabled && <DevLogin />}
      <RealLogin service={auth} login={login} />
    </>
  )
}

const PROVIDERS = [
  { id: 'google', name: 'Google', Icon: GoogleIcon, look: 'button-quiet' },
  { id: 'github', name: 'GitHub', Icon: GitHubIcon, look: 'button' },
] as const

/** The login for real people. Only what is switched on in Supabase can be used. */
function RealLogin({ service, login }: { service: AuthService | null; login: LoginOptions | null }) {
  const [error, setError] = useState<Error | null>(null)
  const ready = login?.providers ?? []
  const missing = PROVIDERS.filter(({ id }) => !ready.includes(id)).map(({ name }) => name)
  const unreachable = login?.providers === null

  async function goTo(provider: Provider) {
    if (!service) return
    try {
      window.location.assign(await getLoginAddress(service, provider))
    } catch {
      setError(new Error('The login could not start. Try again.'))
    }
  }

  return (
    <section aria-label="Log in with your own account" className="mt-8 space-y-3.5">
      {error && <ErrorMessage error={error} />}
      <p id="real-login-note" className="text-muted">
        {unreachable
          ? 'The login service did not answer. Check your internet connection, then refresh this page.'
          : `${listNames([...missing, 'email'])} login ${missing.length ? 'are' : 'is'} not connected yet.`}
      </p>
      {PROVIDERS.map(({ id, name, Icon, look }) => (
        <button
          key={id}
          type="button"
          className={`${look} w-full gap-3`}
          disabled={!ready.includes(id)}
          aria-describedby={ready.includes(id) ? undefined : 'real-login-note'}
          onClick={() => goTo(id)}
        >
          <Icon />
          Continue with {name}
        </button>
      ))}
      <EmailLogin />
    </section>
  )
}

/** "Google, GitHub and email" */
function listNames(names: string[]) {
  const text = new Intl.ListFormat('en-GB').format(names)
  return text[0].toUpperCase() + text.slice(1)
}

/** Switched off until email login is built. */
function EmailLogin() {
  return (
    <form onSubmit={(event) => event.preventDefault()}>
      <fieldset disabled aria-describedby="real-login-note" className="space-y-3.5">
        <legend className="sr-only">Log in with email</legend>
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
    </section>
  )
}

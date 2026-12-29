import { useCallback, useState } from 'react'
import { Link, useLocation } from 'react-router'
import { WithAuthService } from '../components/AuthLayout'
import { ErrorMessage, Loading } from '../components/Feedback'
import { EmailField, PasswordField } from '../components/LoginFields'
import { Page } from '../components/Page'
import { GitHubIcon, GoogleIcon } from '../components/ProviderIcons'
import { useLoad } from '../hooks/useLoad'
import { useSubmit } from '../hooks/useSubmit'
import {
  getLoginAddress,
  logInWithEmail,
  LoginError,
  prepareLogin,
  sendConfirmationAgain,
  type Provider,
} from '../services/auth'
import { session } from '../services/session'
import type { AuthService } from '../types/api'

export function LoginPage() {
  return (
    <Page title="Log in">
      {session.wasEndedByServer() && (
        <Notice>Your login has ended. Log in again to continue.</Notice>
      )}
      <WithAuthService>{(service) => <LoginChoices service={service} />}</WithAuthService>
    </Page>
  )
}

function Notice({ children }: { children: string }) {
  return (
    <p role="status" className="mb-6 border-2 border-ink p-4 font-semibold">
      {children}
    </p>
  )
}

/** What Google, GitHub or an email link put in the address when they sent someone back here. */
function useReturn() {
  const { search } = useLocation()
  const params = new URLSearchParams(search)
  return {
    code: params.get('code'),
    error: params.get('error_code') ?? params.get('error'),
    confirmed: params.get('confirmed') === 'yes',
  }
}

function LoginChoices({ service }: { service: AuthService }) {
  const { code, error, confirmed } = useReturn()
  const load = useCallback(() => prepareLogin(service, code), [service, code])
  const { state, reload } = useLoad(load)

  if (state.status === 'loading') {
    return code ? <p role="status">Logging you in…</p> : <Loading what="login" />
  }
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />

  const { methods, failed } = state.data
  if (!methods) {
    return (
      <ErrorMessage
        error={new Error('The login service did not answer. Check your internet connection.')}
        onRetry={reload}
      />
    )
  }

  const providers = PROVIDERS.filter(({ id }) => methods.includes(id))
  return (
    <>
      {error || (failed && !confirmed) ? (
        <div className="mb-6">
          <ErrorMessage error={new Error(explain(error))} />
        </div>
      ) : (
        // The link was opened in another browser, so it confirmed the email but could not log in.
        confirmed && <Notice>Your email is confirmed. You can log in now.</Notice>
      )}
      <ProviderButtons service={service} providers={providers} />
      {methods.includes('email') && (
        <>
          {providers.length > 0 && <p className="my-5 text-center text-muted">or use your email</p>}
          <EmailLogin service={service} />
        </>
      )}
    </>
  )
}

function explain(error: string | null) {
  if (error === 'access_denied') return 'The login was cancelled. Choose how you want to log in.'
  if (error === 'otp_expired') {
    return 'This link is too old or was already used. Log in to continue, or to get a new link.'
  }
  return 'The login did not work. Try again.'
}

const PROVIDERS = [
  { id: 'google', name: 'Google', Icon: GoogleIcon, look: 'button-quiet' },
  { id: 'github', name: 'GitHub', Icon: GitHubIcon, look: 'button' },
] as const

function ProviderButtons({
  service,
  providers,
}: {
  service: AuthService
  providers: (typeof PROVIDERS)[number][]
}) {
  const [error, setError] = useState<Error | null>(null)

  async function goTo(provider: Provider) {
    try {
      window.location.assign(await getLoginAddress(service, provider))
    } catch {
      setError(new Error('The login could not start. Try again.'))
    }
  }

  return (
    <div className="space-y-3.5">
      {error && <ErrorMessage error={error} />}
      {providers.map(({ id, name, Icon, look }) => (
        <button
          key={id}
          type="button"
          className={`${look} w-full gap-3`}
          onClick={() => goTo(id)}
        >
          <Icon />
          Continue with {name}
        </button>
      ))}
    </div>
  )
}

function EmailLogin({ service }: { service: AuthService }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { submit, sending, error } = useSubmit(() => logInWithEmail(service, email, password))
  const unconfirmed = error instanceof LoginError && error.code === 'email_not_confirmed'

  return (
    <>
      <form onSubmit={submit} className="space-y-3.5">
        {error && <ErrorMessage error={error} />}
        {unconfirmed && <SendAgain service={service} email={email} />}
        <EmailField value={email} onChange={setEmail} />
        <PasswordField value={password} onChange={setPassword} />
        <button
          type="submit"
          className="button w-full border-signal bg-signal"
          aria-disabled={sending}
        >
          {sending ? 'Logging in…' : 'Log in with email'}
        </button>
      </form>
      <div className="mt-4 flex flex-wrap justify-between gap-x-6">
        <Link to="/forgot-password" className="py-2.5">
          Forgot your password?
        </Link>
        <Link to="/signup" className="py-2.5">
          Create an account
        </Link>
      </div>
    </>
  )
}

export function SendAgain({ service, email }: { service: AuthService; email: string }) {
  const [sent, setSent] = useState(false)
  const { submit, sending, error } = useSubmit(async () => {
    await sendConfirmationAgain(service, email)
    setSent(true)
  })
  if (sent) {
    return (
      <p role="status">
        If this is a new account, a new link is on its way. Only the newest one works.
      </p>
    )
  }
  return (
    <>
      {error && <ErrorMessage error={error} />}
      <button
        type="button"
        className="button-quiet w-full"
        aria-disabled={sending}
        onClick={() => submit()}
      >
        {sending ? 'Sending…' : 'Send the link again'}
      </button>
    </>
  )
}

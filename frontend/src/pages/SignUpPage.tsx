import { useState } from 'react'
import { Link } from 'react-router'
import { WithAuthService } from '../components/AuthLayout'
import { ErrorMessage } from '../components/Feedback'
import { EmailField, PasswordField } from '../components/LoginFields'
import { Page } from '../components/Page'
import { useSubmit } from '../hooks/useSubmit'
import { sendPasswordLink, signUp } from '../services/auth'
import type { AuthService } from '../types/api'
import { SendAgain } from './LoginPage'

export function SignUpPage() {
  const [sentTo, setSentTo] = useState<string | null>(null)
  return (
    <Page title={sentTo ? 'Check your email' : 'Create account'}>
      <WithAuthService>
        {(service) =>
          sentTo ? (
            <CheckEmail service={service} email={sentTo} />
          ) : (
            <SignUpForm service={service} onSent={setSentTo} />
          )
        }
      </WithAuthService>
    </Page>
  )
}

function SignUpForm({
  service,
  onSent,
}: {
  service: AuthService
  onSent: (email: string) => void
}) {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const { submit, sending, error } = useSubmit(async () => {
    const mustConfirm = await signUp(service, { name: name.trim(), email, password })
    if (mustConfirm) onSent(email)
  })

  return (
    <>
      <form onSubmit={submit} className="space-y-3.5">
        {error && <ErrorMessage error={error} />}
        <div>
          <label htmlFor="name" className="label">
            Your name
          </label>
          <input
            id="name"
            autoComplete="name"
            required
            maxLength={80}
            className="field"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <EmailField value={email} onChange={setEmail} />
        <PasswordField value={password} onChange={setPassword} isNew />
        <button
          type="submit"
          className="button w-full border-signal bg-signal"
          aria-disabled={sending}
        >
          {sending ? 'Creating your account…' : 'Create account'}
        </button>
      </form>
      <p className="mt-4 py-2.5">
        Already have an account? <Link to="/login">Log in</Link>
      </p>
    </>
  )
}

/**
 * Supabase does not tell us whether the address already has an account, and then sends nothing. So
 * this page offers the way in for both cases.
 */
function CheckEmail({ service, email }: { service: AuthService; email: string }) {
  const [passwordLinkSent, setPasswordLinkSent] = useState(false)
  const { submit, sending, error } = useSubmit(async () => {
    await sendPasswordLink(service, email)
    setPasswordLinkSent(true)
  })

  if (passwordLinkSent) {
    return (
      <p role="status">
        We asked for a password link for <strong className="break-words">{email}</strong>. Open it in
        this browser. Nothing there? Look in your spam folder.
      </p>
    )
  }
  return (
    <div className="space-y-8">
      <section className="space-y-3.5">
        <h2>New here?</h2>
        <p>
          Open the link that we sent to <strong className="break-words">{email}</strong>, in this
          browser. Nothing there? Look in your spam folder.
        </p>
        <SendAgain service={service} email={email} />
      </section>
      <section className="space-y-3.5">
        <h2>Used this email before?</h2>
        <p>
          Then you already have an account, also if you used Google or GitHub, and no link was sent.{' '}
          <Link to="/login">Log in</Link> the same way as before, or add a password.
        </p>
        {error && <ErrorMessage error={error} />}
        <button
          type="button"
          className="button w-full"
          aria-disabled={sending}
          onClick={() => submit()}
        >
          {sending ? 'Sending…' : 'Send me a password link'}
        </button>
      </section>
    </div>
  )
}

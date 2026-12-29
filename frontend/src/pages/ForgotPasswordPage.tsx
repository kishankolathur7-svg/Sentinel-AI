import { useState } from 'react'
import { Link } from 'react-router'
import { WithAuthService } from '../components/AuthLayout'
import { ErrorMessage } from '../components/Feedback'
import { EmailField } from '../components/LoginFields'
import { Page } from '../components/Page'
import { useSubmit } from '../hooks/useSubmit'
import { sendPasswordLink } from '../services/auth'
import type { AuthService } from '../types/api'

export function ForgotPasswordPage() {
  const [sentTo, setSentTo] = useState<string | null>(null)
  return (
    <Page title={sentTo ? 'Check your email' : 'Forgot password'}>
      {sentTo ? (
        <p>
          If <strong className="break-words">{sentTo}</strong> has an account, we sent it a link to
          choose a new password. Open the link in this browser. Nothing there? Look in your spam
          folder.
        </p>
      ) : (
        <WithAuthService>
          {(service) => <ForgotPasswordForm service={service} onSent={setSentTo} />}
        </WithAuthService>
      )}
      <p className="mt-4 py-2.5">
        <Link to="/login">Back to log in</Link>
      </p>
    </Page>
  )
}

function ForgotPasswordForm({
  service,
  onSent,
}: {
  service: AuthService
  onSent: (email: string) => void
}) {
  const [email, setEmail] = useState('')
  const { submit, sending, error } = useSubmit(async () => {
    await sendPasswordLink(service, email)
    onSent(email)
  })
  return (
    <form onSubmit={submit} className="space-y-3.5">
      {error && <ErrorMessage error={error} />}
      <p>Type your email. We send you a link to choose a new password.</p>
      <EmailField value={email} onChange={setEmail} />
      <button
        type="submit"
        className="button w-full border-signal bg-signal"
        aria-disabled={sending}
      >
        {sending ? 'Sending…' : 'Send the link'}
      </button>
    </form>
  )
}

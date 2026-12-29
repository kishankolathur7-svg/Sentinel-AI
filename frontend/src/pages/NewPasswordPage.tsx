import { useCallback, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { WithAuthService } from '../components/AuthLayout'
import { ErrorMessage, Loading } from '../components/Feedback'
import { PasswordField } from '../components/LoginFields'
import { Page } from '../components/Page'
import { useLoad } from '../hooks/useLoad'
import { useSubmit } from '../hooks/useSubmit'
import { canSetPassword, setPassword } from '../services/auth'
import type { AuthService } from '../types/api'

/** The link in the "forgot password" email opens this page. */
export function NewPasswordPage() {
  return (
    <Page title="New password">
      <WithAuthService>{(service) => <CheckLink service={service} />}</WithAuthService>
    </Page>
  )
}

function CheckLink({ service }: { service: AuthService }) {
  const [search] = useSearchParams()
  const code = search.get('code')
  const load = useCallback(() => canSetPassword(service, code), [service, code])
  const { state, reload } = useLoad(load)

  if (state.status === 'loading') return <Loading what="your link" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  if (search.has('error') || !state.data) {
    return (
      <>
        <ErrorMessage
          error={
            new Error(
              'This link does not work. It may be too old, already used, or opened in another browser.',
            )
          }
        />
        <Link to="/forgot-password" className="button mt-5">
          Get a new link
        </Link>
      </>
    )
  }
  // The code works once. Without it in the address, refreshing the page is safe.
  if (code) return <Navigate to="/new-password" replace />
  return <NewPasswordForm service={service} />
}

function NewPasswordForm({ service }: { service: AuthService }) {
  const navigate = useNavigate()
  const [password, setNewPassword] = useState('')
  const { submit, sending, error } = useSubmit(async () => {
    await setPassword(service, password)
    await navigate('/', { replace: true })
  })
  return (
    <form onSubmit={submit} className="space-y-3.5">
      {error && <ErrorMessage error={error} />}
      <PasswordField value={password} onChange={setNewPassword} isNew />
      <button
        type="submit"
        className="button w-full border-signal bg-signal"
        aria-disabled={sending}
      >
        {sending ? 'Saving…' : 'Save and log in'}
      </button>
    </form>
  )
}

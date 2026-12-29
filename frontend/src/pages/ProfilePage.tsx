import { useCallback, useId, useState, type ReactNode } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router'
import { WithAuthService } from '../components/AuthLayout'
import { DateTime } from '../components/DateTime'
import { ErrorMessage, Loading } from '../components/Feedback'
import { Page } from '../components/Page'
import { GitHubIcon, GoogleIcon } from '../components/ProviderIcons'
import { useLoad } from '../hooks/useLoad'
import { useSession } from '../hooks/useSession'
import { useSubmit } from '../hooks/useSubmit'
import {
  disconnect,
  explainConnecting,
  finishConnecting,
  getAccount,
  getConnectAddress,
  logOut,
  logOutEverywhere,
  saveName,
  type Account,
  type Provider,
} from '../services/auth'
import type { AuthService, Role } from '../types/api'
import './ProfilePage.css'

const TITLES: Record<Provider, string> = { google: 'Google', github: 'GitHub' }

const ROLES: Record<Role, { title: string; can: string }> = {
  user: { title: 'User', can: 'You can create tasks and see your own.' },
  auditor: { title: 'Auditor', can: 'You can create tasks and read the audit log.' },
  admin: { title: 'Admin', can: 'You can create tasks and read the audit log.' },
}

export function ProfilePage() {
  return (
    <Page title="Your profile">
      <WithAuthService>{(service) => <ComeBack service={service} />}</WithAuthService>
    </Page>
  )
}

/** Google and GitHub send people back here with a code that finishes connecting. */
function ComeBack({ service }: { service: AuthService }) {
  const [search] = useSearchParams()
  const code = search.get('code')
  const load = useCallback(
    async () => code === null || (await finishConnecting(service, code)),
    [service, code],
  )
  const { state } = useLoad(load)

  if (state.status === 'loading') return <Loading what="your profile" />
  // The code works once. Without it in the address, refreshing the page is safe.
  if (code) {
    const worked = state.status === 'ready' && state.data
    const next = worked ? `connected=${search.get('connected') ?? ''}` : 'error_code=failed'
    return <Navigate to={`/profile?${next}`} replace />
  }
  return <LoadAccount service={service} />
}

function LoadAccount({ service }: { service: AuthService }) {
  const load = useCallback(() => getAccount(service), [service])
  const { state, reload } = useLoad(load)
  if (state.status === 'loading') return <Loading what="your profile" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  return (
    <>
      <WaysToLogIn service={service} account={state.data} onChange={reload} />
      <div className="mt-11 grid items-start gap-x-14 gap-y-10 min-[54rem]:grid-cols-2">
        <Details service={service} account={state.data} />
        <AccountFacts service={service} account={state.data} />
      </div>
    </>
  )
}

interface Props {
  service: AuthService
  account: Account
}

function WaysToLogIn({ service, account, onChange }: Props & { onChange: () => void }) {
  const [search, setSearch] = useSearchParams()
  const [message, setMessage] = useState('')
  const { google, github } = account.connections
  const on = { google: !!google, github: !!github, email: account.hasPassword }

  const failed = search.get('error_code') ?? search.get('error')
  const connected = search.get('connected') as Provider | null
  const news =
    message ||
    (!failed && connected && account.connections[connected]
      ? `${TITLES[connected]} is connected. You can now log in with it.`
      : '')

  function clearNews() {
    setMessage('')
    setSearch({}, { replace: true })
  }

  const connecting = useSubmitWith(async (provider: Provider) => {
    clearNews()
    window.location.assign(await getConnectAddress(service, provider))
  })
  const disconnecting = useSubmitWith(async (provider: Provider) => {
    const connection = account.connections[provider]
    if (!connection) return
    clearNews()
    await disconnect(service, connection)
    setMessage(`${TITLES[provider]} is disconnected.`)
    onChange()
  })
  const busy = connecting.sending || disconnecting.sending
  const error =
    connecting.error ??
    disconnecting.error ??
    (failed ? new Error(explainConnecting(failed)) : null)

  function row(provider: Provider, icon: ReactNode) {
    const connection = account.connections[provider]
    const canPress = !connection || account.canDisconnect
    const action = connection ? disconnecting : connecting
    const word = connection ? 'Disconnect' : 'Connect'
    return (
      <Way icon={icon} title={TITLES[provider]} note={connection?.account ?? 'Not connected'}>
        {canPress && (
          <button
            type="button"
            className={WAY_BUTTON}
            aria-label={`${word} ${TITLES[provider]}`}
            aria-disabled={busy}
            onClick={() => !busy && action.start(provider)}
          >
            {word}
          </button>
        )}
      </Way>
    )
  }

  return (
    <section aria-labelledby="ways" className="bg-ink text-white">
      <div className="px-[clamp(1.125rem,2.6vw,2.25rem)] pt-6.5 pb-1.5">
        <h2 id="ways">Ways to log in</h2>
        <p className="mt-2 max-w-[52ch] text-soft">
          Every connected way brings you to this same account.
        </p>
      </div>
      <div className="ways pl-[clamp(1.125rem,2.6vw,2.25rem)]">
        <ul className="min-w-0">
          {row('google', <GoogleIcon />)}
          {row('github', <GitHubIcon />)}
          <Way
            icon={<EmailIcon />}
            title="Email and password"
            note={account.hasPassword ? account.email : 'No password yet'}
          >
            <Link to="/new-password" className={WAY_BUTTON}>
              {account.hasPassword ? 'Change password' : 'Set a password'}
            </Link>
          </Way>
        </ul>
        <WideLines on={on} />
        <NarrowLines on={on} />
      </div>
      <div className="px-[clamp(1.125rem,2.6vw,2.25rem)] pb-5">
        {error && <ErrorMessage error={error} />}
        {!account.canDisconnect && (google || github) && (
          <p className="text-soft">
            To disconnect {google ? 'Google' : 'GitHub'}, first connect another account.
          </p>
        )}
        <p role="status" className="min-h-6 font-semibold">
          {news}
        </p>
      </div>
    </section>
  )
}

const WAY_BUTTON =
  'inline-flex min-h-11 cursor-pointer items-center rounded-full border-2 border-white px-5 font-bold whitespace-nowrap no-underline hover:opacity-85 aria-disabled:cursor-wait aria-disabled:opacity-60'

/** useSubmit for buttons in a list: `start` says which one was pressed. */
function useSubmitWith(send: (provider: Provider) => Promise<void>) {
  const [error, setError] = useState<Error | null>(null)
  const [sending, setSending] = useState(false)
  async function start(provider: Provider) {
    setError(null)
    setSending(true)
    try {
      await send(provider)
    } catch (cause) {
      setError(cause as Error)
    } finally {
      setSending(false)
    }
  }
  return { start, error, sending }
}

interface WayProps {
  icon: ReactNode
  title: string
  note: string
  children: ReactNode
}

function Way({ icon, title, note, children }: WayProps) {
  return (
    <li className="way">
      {icon}
      <div className="min-w-0">
        <h3 className="text-3xl leading-none">{title}</h3>
        <p className="leading-snug wrap-anywhere text-soft">{note}</p>
      </div>
      <div className="way-action">{children}</div>
    </li>
  )
}

type On = Record<'google' | 'github' | 'email', boolean>

/** Decoration: the text next to it says the same. A dashed line is not connected. */
function WideLines({ on }: { on: On }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 300 312"
      preserveAspectRatio="xMaxYMid slice"
      className="ways-wide h-[312px] w-full fill-none"
    >
      <Line on={on.github} d="M0 156H190" width={12} />
      <Line on={on.google} d="M0 52H54L158 156H190" width={12} />
      <Line on={on.email} d="M0 260H54L158 156H190" width={12} />
      <circle cx="226" cy="156" r="44" strokeWidth="12" className="fill-ink stroke-white" />
      <text x="226" y="167" textAnchor="middle" className="fill-white font-sign text-[34px] font-extrabold">
        You
      </text>
    </svg>
  )
}

function NarrowLines({ on }: { on: On }) {
  return (
    <svg aria-hidden="true" width="62" height="414" viewBox="0 0 62 414" className="ways-narrow fill-none">
      <Line on={on.github} d="M0 207H16" width={8} />
      <Line on={on.google} d="M0 69H8L34 95V190" width={8} />
      <Line on={on.email} d="M0 345H8L34 319V224" width={8} />
      <circle cx="34" cy="207" r="20" strokeWidth="8" className="fill-ink stroke-white" />
    </svg>
  )
}

function Line({ on, d, width }: { on: boolean; d: string; width: number }) {
  return (
    <>
      <path d={d} strokeWidth="3" strokeDasharray="4 8" className="stroke-off" />
      <path d={d} pathLength="1" strokeWidth={width} data-on={on} className="way-line stroke-white" />
    </>
  )
}

function EmailIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="fill-none stroke-current" strokeWidth="2.5">
      <path d="M2 5h20v14H2zM2 6l10 8 10-8" />
    </svg>
  )
}

function Details({ service, account }: Props) {
  const id = useId()
  const [name, setName] = useState(account.name)
  const [saved, setSaved] = useState(false)
  const { submit, sending, error } = useSubmit(async () => {
    setSaved(false)
    await saveName(service, name.trim())
    setSaved(true)
  })
  return (
    <section aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>Your details</h2>
      <form onSubmit={submit} className="mt-4.5 space-y-5">
        {error && <ErrorMessage error={error} />}
        <div>
          <label htmlFor={`${id}-name`} className="label">
            Name
          </label>
          <input
            id={`${id}-name`}
            className="field"
            autoComplete="name"
            required
            pattern=".*\S.*"
            title="Type your name"
            maxLength={80}
            value={name}
            onChange={(event) => {
              setName(event.target.value)
              setSaved(false)
            }}
          />
        </div>
        <div>
          <label htmlFor={`${id}-email`} className="label">
            Email
          </label>
          <input
            id={`${id}-email`}
            type="email"
            className="field border-off bg-ground"
            readOnly
            aria-describedby={`${id}-email-hint`}
            value={account.email}
          />
          <p id={`${id}-email-hint`} className="mt-1.5 text-muted">
            You cannot change your email here.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-x-4.5 gap-y-3">
          <button type="submit" className="button" aria-disabled={sending}>
            {sending ? 'Saving…' : 'Save name'}
          </button>
          <span role="status" className="font-semibold">
            {saved && 'Saved'}
          </span>
        </div>
      </form>
    </section>
  )
}

function AccountFacts({ service, account }: Props) {
  const id = useId()
  const role = ROLES[useSession()?.role ?? 'user']
  const { submit, sending, error } = useSubmit(() => logOutEverywhere(service))
  return (
    <section aria-labelledby={id}>
      <h2 id={id}>Your account</h2>
      <dl className="mt-4.5">
        <Fact term="Role" hint={`${role.can} Only an admin can change your role.`}>
          {role.title}
        </Fact>
        <Fact term="Joined">
          <DateTime value={account.joinedAt} />
        </Fact>
        {account.lastLoginAt && (
          <Fact term="Last login">
            <DateTime value={account.lastLoginAt} />
          </Fact>
        )}
      </dl>
      <div className="border-t-2 pt-4.5">
        {error && <ErrorMessage error={error} />}
        <div className="flex flex-wrap gap-3">
          <button type="button" className="button" onClick={() => logOut()}>
            Log out
          </button>
          <button
            type="button"
            className="button-quiet"
            aria-disabled={sending}
            aria-describedby={`${id}-hint`}
            onClick={() => submit()}
          >
            Log out on all devices
          </button>
        </div>
        <p id={`${id}-hint`} className="mt-2.5 text-muted">
          Other devices can take up to an hour to log out.
        </p>
      </div>
    </section>
  )
}

function Fact({ term, hint, children }: { term: string; hint?: string; children: ReactNode }) {
  return (
    <div className="border-t-2 pt-3.5 pb-4.5">
      <dt className="font-semibold">{term}</dt>
      <dd>
        <span className="font-sign text-3xl leading-none font-extrabold">{children}</span>
        {hint && <span className="mt-1 block text-muted">{hint}</span>}
      </dd>
    </div>
  )
}

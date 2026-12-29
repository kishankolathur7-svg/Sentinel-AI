import { useCallback, type ReactNode } from 'react'
import { Link, Navigate, Outlet } from 'react-router'
import { useLoad } from '../hooks/useLoad'
import { useSession } from '../hooks/useSession'
import { api } from '../services/api'
import type { AuthService } from '../types/api'
import './AuthLayout.css'
import { ErrorMessage, Loading } from './Feedback'
import { Logo } from './Logo'

/** The frame around logging in, making an account and choosing a password. */
export function AuthLayout() {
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
          <Outlet />
        </div>
      </main>
      <NextStop />
    </div>
  )
}

/** Pages that make no sense once you are logged in. */
export function GuestsOnly() {
  return useSession() ? <Navigate to="/" replace /> : <Outlet />
}

/** Asks our API where people log in, then shows the form. */
export function WithAuthService({ children }: { children: (service: AuthService) => ReactNode }) {
  const load = useCallback(async () => (await api.getHealth()).auth, [])
  const { state, reload } = useLoad(load)

  if (state.status === 'loading') return <Loading what="login" />
  if (state.status === 'error') return <ErrorMessage error={state.error} onRetry={reload} />
  if (!state.data) {
    return (
      <ErrorMessage
        error={new Error('Login is not set up on this server yet. README.md explains how.')}
      />
    )
  }
  return children(state.data)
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
        <path pathLength="1" className="next-line" d="M170 -20V330L330 490V900" strokeWidth="18" />
        <circle cx="330" cy="690" r="250" className="next-circle fill-signal stroke-none" />
        <circle cx="170" cy="150" r="22" strokeWidth="12" className="next-stop fill-ink" />
        <circle cx="170" cy="290" r="22" strokeWidth="12" className="next-stop fill-ink" />
      </svg>
      <p className="next-words relative pb-1 text-center font-sign text-[clamp(4rem,7.8vw,6.5rem)] leading-[0.86] font-extrabold tracking-[-0.015em]">
        Next stop:
        <br />
        your work
      </p>
    </div>
  )
}

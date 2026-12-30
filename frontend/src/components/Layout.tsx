import type { ReactNode } from 'react'
import { Link, Navigate, Outlet, useLocation } from 'react-router'
import { countBusy, useMyCounts } from '../hooks/useMyCounts'
import { useSession } from '../hooks/useSession'
import { canReadAuditLog, ROLES } from '../services/session'
import type { MyCounts } from '../types/api'
import './Layout.css'
import { Logo } from './Logo'

interface Stop {
  to: string
  label: string
  icon: ReactNode
}

const DASHBOARD: Stop = {
  to: '/dashboard',
  label: 'Dashboard',
  icon: <path d="M4 20V11M12 20V4M20 20v-6" />,
}
const AUDIT: Stop = {
  to: '/audit',
  label: 'Audit log',
  icon: <path d="M6 3h12v18H6zM9.5 8.5h5M9.5 12.5h5M9.5 16.5h2.5" />,
}
const TASKS: Stop = {
  to: '/tasks',
  label: 'Tasks',
  icon: <path d="M3.5 6.5l1.8 1.8L8.5 5M3.5 16.5l1.8 1.8 3.2-3.3M12.5 7H21M12.5 17H21" />,
}
const FILES: Stop = {
  to: '/files',
  label: 'Files',
  icon: <path d="M3 19V5h6.5l2.5 3h9v11z" />,
}
const ANALYTICS: Stop = {
  to: '/analytics',
  label: 'Analytics',
  icon: <path d="M3 16.5l5.5-6 4.5 4L21 6M15.5 6H21v5.5" />,
}

interface Group {
  id: string
  title: string
  stops: Stop[]
}

const USER_MENU: Group[] = [{ id: 'work', title: 'Your work', stops: [TASKS, FILES, ANALYTICS] }]
const STAFF_MENU: Group[] = [
  { id: 'check', title: 'Check the website', stops: [DASHBOARD, AUDIT] },
  { id: 'work', title: 'Your work', stops: [TASKS, FILES] },
]

/** What is going on behind a stop. `act` makes the stop red: the person has to do something. */
function getNote(to: string, counts: MyCounts | null): { text: string; act: boolean } | null {
  if (!counts) return null
  if (to === '/tasks') {
    const waiting = counts.tasks.WAITING_APPROVAL ?? 0
    if (waiting > 0) return { text: `${waiting} waiting for you`, act: true }
    const busy = countBusy(counts)
    if (busy > 0) return { text: `${busy} running`, act: false }
  }
  if (to === '/files') {
    const failed = counts.documents.FAILED ?? 0
    if (failed > 0) return { text: `${failed} could not be read`, act: true }
  }
  return null
}

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      width="22"
      height="22"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.4"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {children}
    </svg>
  )
}

/** The frame around every page that needs a login. */
export function Layout() {
  const user = useSession()
  const { pathname } = useLocation()
  const counts = useMyCounts(user?.accessToken, pathname)
  if (!user) return <Navigate to="/login" replace />

  const menu = canReadAuditLog(user.role) ? STAFF_MENU : USER_MENU
  const markIf = (isCurrent: boolean) => (isCurrent ? 'page' : undefined)
  const isNewTask = pathname === '/tasks/new'

  return (
    <div className="min-h-screen min-[54rem]:grid min-[54rem]:grid-cols-[16.5rem_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:bg-white focus:p-3"
      >
        Skip to content
      </a>
      <header className="side">
        <Link to="/" className="side-logo">
          <Logo />
        </Link>
        <Link to="/tasks/new" className="side-new" aria-current={markIf(isNewTask)}>
          <Icon>
            <path d="M12 5v14M5 12h14" />
          </Icon>
          New task
        </Link>
        <nav aria-label="Main">
          {menu.map(({ id, title, stops }) => (
            <div key={id} className="side-group">
              <p id={`menu-${id}`}>{title}</p>
              <ul aria-labelledby={`menu-${id}`}>
                {stops.map(({ to, label, icon }) => {
                  const note = getNote(to, counts)
                  // The page of a single task belongs to "Tasks".
                  const isOneTask = to === '/tasks' && pathname.startsWith('/tasks/') && !isNewTask
                  return (
                    <li key={to}>
                      <Link to={to} aria-current={markIf(pathname === to || isOneTask)}>
                        <span className={note?.act ? 'side-stop act' : 'side-stop'}>
                          <Icon>{icon}</Icon>
                        </span>
                        <span className="min-w-0">
                          <span className="side-label">{label}</span>{' '}
                          {note && <small>{note.text}</small>}
                        </span>
                      </Link>
                    </li>
                  )
                })}
              </ul>
            </div>
          ))}
        </nav>
        <Link
          to="/profile"
          className="side-profile"
          aria-label={`${user.name}, your profile`}
          aria-current={markIf(pathname === '/profile')}
        >
          <span aria-hidden="true" className="side-face">
            {[...user.name.trim()][0]?.toUpperCase()}
          </span>
          <span className="side-name">
            <strong>{user.name}</strong>
            <small>{ROLES[user.role]}</small>
          </span>
        </Link>
      </header>
      <main
        id="main"
        tabIndex={-1}
        className="w-full max-w-7xl min-w-0 px-[clamp(1.25rem,4vw,3.5rem)] pt-8 pb-16 outline-none max-[54rem]:pb-36"
      >
        <Outlet />
      </main>
    </div>
  )
}

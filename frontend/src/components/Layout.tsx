import { Link, Navigate, Outlet, useLocation } from 'react-router'
import { countBusy, useMyCounts } from '../hooks/useMyCounts'
import { useSession } from '../hooks/useSession'
import { canReadAuditLog, ROLES } from '../services/session'
import type { MyCounts } from '../types/api'
import { Icon, type IconName } from './Icon'
import './Layout.css'
import { Logo } from './Logo'

interface Stop {
  to: string
  label: string
  icon: IconName
}

const DASHBOARD: Stop = { to: '/dashboard', label: 'Dashboard', icon: 'dashboard' }
const AUDIT: Stop = { to: '/audit', label: 'Audit log', icon: 'audit' }
const TASKS: Stop = { to: '/tasks', label: 'Tasks', icon: 'tasks' }
const FILES: Stop = { to: '/files', label: 'Files', icon: 'files' }

interface Group {
  id: string
  title: string
  stops: Stop[]
}

const USER_MENU: Group[] = [{ id: 'work', title: 'Your work', stops: [DASHBOARD, TASKS, FILES] }]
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
          <Icon name="plus" />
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
                          <Icon name={icon} />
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

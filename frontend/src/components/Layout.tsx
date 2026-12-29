import { Link, Navigate, Outlet, useLocation } from 'react-router'
import { useSession } from '../hooks/useSession'
import { logOut } from '../services/auth'
import { canReadAuditLog } from '../services/session'
import { Logo } from './Logo'

const LINKS = [
  { to: '/audit', label: 'Audit log' },
  { to: '/tasks', label: 'Tasks' },
  { to: '/tasks/new', label: 'New task' },
  { to: '/analytics', label: 'Analytics' },
]

/** The page of a single task belongs to "Tasks", but "New task" is its own stop. */
function currentLink(path: string) {
  if (LINKS.some((link) => link.to === path)) return path
  return path.startsWith('/tasks/') ? '/tasks' : null
}

/** The frame around every page that needs a login. */
export function Layout() {
  const user = useSession()
  const { pathname } = useLocation()
  if (!user) return <Navigate to="/login" replace />
  const links = LINKS.filter((link) => link.to !== '/audit' || canReadAuditLog(user.role))
  const current = currentLink(pathname)

  return (
    <div className="min-h-screen min-[54rem]:grid min-[54rem]:grid-cols-[14.75rem_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:bg-white focus:p-3"
      >
        Skip to content
      </a>
      <header className="grid grid-cols-[1fr_auto] items-center bg-ink px-5 pt-2 pb-3.5 text-white min-[54rem]:sticky min-[54rem]:top-0 min-[54rem]:flex min-[54rem]:h-screen min-[54rem]:flex-col min-[54rem]:items-stretch min-[54rem]:overflow-y-auto min-[54rem]:px-6 min-[54rem]:pt-4.5 min-[54rem]:pb-7">
        <Link to="/" className="py-2 no-underline">
          <Logo />
        </Link>
        <nav aria-label="Main" className="order-last col-span-2 mt-1.5 min-[54rem]:order-none min-[54rem]:mt-11">
          <ul className="menu flex min-[54rem]:block">
            {links.map((link) => (
              <li key={link.to} className="flex-1">
                <Link to={link.to} aria-current={link.to === current ? 'page' : undefined}>
                  {link.label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <div className="flex items-center gap-4 min-[54rem]:mt-auto min-[54rem]:block">
          <p>
            <strong className="block text-lg wrap-anywhere max-[54rem]:text-base">{user.name}</strong>
            <span className="text-soft max-[54rem]:sr-only">Role: {user.role}</span>
          </p>
          <button
            type="button"
            className="min-h-11 cursor-pointer underline underline-offset-4"
            onClick={() => logOut()}
          >
            Log out
          </button>
        </div>
      </header>
      <main
        id="main"
        tabIndex={-1}
        className="w-full max-w-7xl min-w-0 px-[clamp(1.25rem,4vw,3.5rem)] pt-8 pb-16 outline-none"
      >
        <Outlet />
      </main>
    </div>
  )
}

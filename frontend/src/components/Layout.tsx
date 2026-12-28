import { Navigate, NavLink, Outlet } from 'react-router'
import { useSession } from '../hooks/useSession'
import { canReadAuditLog, session } from '../services/session'

const LINKS = [
  { to: '/tasks', label: 'Tasks' },
  { to: '/audit', label: 'Audit log' },
  { to: '/analytics', label: 'Analytics' },
]

/** The frame around every page that needs a login. */
export function Layout() {
  const user = useSession()
  if (!user) return <Navigate to="/login" replace />
  const links = LINKS.filter((link) => link.to !== '/audit' || canReadAuditLog(user.role))

  return (
    <div className="min-h-screen md:grid md:grid-cols-[13rem_1fr]">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:bg-white focus:p-3"
      >
        Skip to content
      </a>
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 bg-ink px-4 py-3 text-white md:sticky md:top-0 md:h-screen md:flex-col md:flex-nowrap md:items-stretch md:gap-8 md:py-6 [&_:focus-visible]:outline-white">
        <p className="text-lg font-semibold md:px-3">Sentinel AI</p>
        <nav aria-label="Main" className="order-last w-full md:order-none">
          <ul className="flex gap-1 md:flex-col">
            {links.map((link) => (
              <li key={link.to}>
                <NavLink
                  to={link.to}
                  className="flex min-h-11 items-center rounded-sm px-3 text-white no-underline hover:underline aria-[current=page]:bg-stripe aria-[current=page]:font-semibold aria-[current=page]:text-ink"
                >
                  {link.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="ml-auto flex items-center gap-3 md:mt-auto md:ml-0 md:block md:px-3">
          <p className="text-sm">
            <span className="block font-semibold">{user.name}</span>
            Role: {user.role}
          </p>
          <button
            type="button"
            className="min-h-11 cursor-pointer text-sm underline underline-offset-2"
            onClick={() => session.set(null)}
          >
            Log out
          </button>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="w-full max-w-5xl min-w-0 px-4 py-8 outline-none md:px-10">
        <Outlet />
      </main>
    </div>
  )
}

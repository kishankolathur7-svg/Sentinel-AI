import { Navigate } from 'react-router'
import { useSession } from '../hooks/useSession'
import type { Role } from '../types/api'
import { LandingPage } from './LandingPage'

/** The first page for each role, after login and at the address "/". */
const FIRST_PAGE: Record<Role, string> = {
  user: '/tasks',
  auditor: '/dashboard',
  admin: '/dashboard',
}

/** Visitors see the landing page. People who are logged in go straight to their work. */
export function HomePage() {
  const user = useSession()
  return user ? <Navigate to={FIRST_PAGE[user.role]} replace /> : <LandingPage />
}

import { Navigate } from 'react-router'
import { useSession } from '../hooks/useSession'
import type { Role } from '../types/api'

/** The first page for each role, after login and at the address "/". */
const FIRST_PAGE: Record<Role, string> = {
  user: '/tasks',
  auditor: '/audit',
  admin: '/audit',
}

export function HomePage() {
  const user = useSession()
  return <Navigate to={user ? FIRST_PAGE[user.role] : '/login'} replace />
}

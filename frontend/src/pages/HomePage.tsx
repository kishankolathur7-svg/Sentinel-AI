import { Navigate } from 'react-router'
import { useSession } from '../hooks/useSession'
import { LandingPage } from './LandingPage'

/** Visitors see the landing page. People who are logged in go straight to their dashboard. */
export function HomePage() {
  return useSession() ? <Navigate to="/dashboard" replace /> : <LandingPage />
}

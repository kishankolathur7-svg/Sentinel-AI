import { Navigate } from 'react-router'
import { useSession } from '../hooks/useSession'
import { AdminDashboard } from './AdminDashboard'
import { AuditorDashboard } from './AuditorDashboard'
import './DashboardPage.css'

/** Admins and auditors have different work, so they get different dashboards. */
export function DashboardPage() {
  const role = useSession()?.role
  if (role === 'admin') return <AdminDashboard />
  if (role === 'auditor') return <AuditorDashboard />
  return <Navigate to="/tasks" replace />
}

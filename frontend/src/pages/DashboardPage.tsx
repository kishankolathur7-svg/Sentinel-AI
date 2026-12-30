import { useSession } from '../hooks/useSession'
import { AdminDashboard } from './AdminDashboard'
import { AuditorDashboard } from './AuditorDashboard'
import { UserDashboard } from './UserDashboard'

/** Each role has different work, so each one gets a different dashboard. */
export function DashboardPage() {
  const role = useSession()?.role
  if (role === 'admin') return <AdminDashboard />
  if (role === 'auditor') return <AuditorDashboard />
  return <UserDashboard />
}

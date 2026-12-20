import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export function AdminRoute() {
  const { user, isAuthenticated } = useAuth()
  if (!isAuthenticated) return <Navigate to="/signin" replace />
  if (!['VENUE_ADMIN', 'ORGANIZATION_ADMIN', 'ORGANIZATION_STAFF', 'CUSTODIAN'].includes(user?.role)) {
    return <Navigate to="/dashboard" replace />
  }
  return <Outlet />
}

import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export function AdminRoute() {
  const { user, isAuthenticated } = useAuth()
  if (!isAuthenticated) return <Navigate to="/signin" replace />
  if (user?.role !== 'VENUE_ADMIN') return <Navigate to="/dashboard" replace />
  return <Outlet />
}

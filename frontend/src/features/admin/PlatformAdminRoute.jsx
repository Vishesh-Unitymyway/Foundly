import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export function PlatformAdminRoute() {
  const { user, isAuthenticated } = useAuth()
  if (!isAuthenticated) return <Navigate to="/signin" replace />
  if (user?.role !== 'PLATFORM_ADMIN') return <Navigate to="/dashboard" replace />
  return <Outlet />
}

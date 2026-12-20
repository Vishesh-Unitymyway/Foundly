import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from './useAuth'

export function ProtectedRoute() {
  const { isAuthenticated, isRestoring } = useAuth()
  const location = useLocation()

  if (isRestoring) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        <p role="status">Restoring your session...</p>
      </main>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/signin" replace state={{ from: `${location.pathname}${location.search}` }} />
  }

  return <Outlet />
}

import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../features/auth/useAuth'
import { ErrorState } from '../feedback/ErrorState'
import { listMyMatchNotifications } from '../../services/api/matches'

export function AppLayout() {
  const { user, signOut, profileError } = useAuth()
  const navigate = useNavigate()
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const notifications = useQuery({
    queryKey: ['matches', 'notifications', user?.userId],
    queryFn: listMyMatchNotifications,
    refetchInterval: 30000,
    refetchOnWindowFocus: true,
  })

  const logout = () => {
    signOut()
    navigate('/')
  }

  const navClass = ({ isActive }) =>
    `rounded-lg px-3 py-2 text-sm font-medium ${
      isActive ? 'bg-cyan-400 text-slate-950' : 'text-slate-300 hover:bg-slate-800'
    }`

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800">
        <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-5 py-4">
          <NavLink to="/dashboard" className="mr-auto text-xl font-bold text-white">
            FOUNDLY
          </NavLink>
          <NavLink to="/dashboard" className={navClass}>Dashboard</NavLink>
          <NavLink to="/reports" className={navClass}>My reports</NavLink>
          <div className="relative">
            <button
              type="button"
              aria-label="Match notifications"
              aria-expanded={notificationsOpen}
              onClick={() => setNotificationsOpen((open) => !open)}
              className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-slate-300 hover:bg-slate-800"
            >
              <span>Matches</span>
              {notifications.data?.length > 0 && (
                <span className="rounded-full bg-cyan-400 px-2 py-0.5 text-xs font-bold text-slate-950">
                  {notifications.data.length}
                </span>
              )}
            </button>
            {notificationsOpen && (
              <div className="absolute right-0 z-20 mt-2 w-80 max-w-[calc(100vw-2.5rem)] rounded-xl border border-slate-700 bg-slate-900 p-3 shadow-xl">
                <h2 className="px-2 py-1 text-sm font-semibold">Relevant matches</h2>
                {notifications.isLoading && (
                  <p className="px-2 py-3 text-sm text-slate-400">Checking for matches...</p>
                )}
                {notifications.error && (
                  <p role="alert" className="px-2 py-3 text-sm text-red-300">
                    {notifications.error.message}
                  </p>
                )}
                {notifications.data?.length === 0 && (
                  <p className="px-2 py-3 text-sm text-slate-400">
                    No relevant matches yet. We&apos;ll keep checking.
                  </p>
                )}
                <ul className="max-h-72 overflow-y-auto">
                  {notifications.data?.map((match) => (
                    <li key={match.match_id}>
                      <NavLink
                        to={`/reports/${match.report_id}`}
                        onClick={() => setNotificationsOpen(false)}
                        className="block rounded-lg px-2 py-3 hover:bg-slate-800"
                      >
                        <span className="block text-sm font-medium text-cyan-200">
                          {match.label} · {match.counterpart_category}
                        </span>
                        <span className="mt-1 block text-xs text-slate-400">
                          {Math.round(match.score * 100)}% match · Open your report
                        </span>
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          <NavLink to="/claims" className={navClass}>My claims</NavLink>
          {['VENUE_ADMIN', 'ORGANIZATION_ADMIN'].includes(user?.role) && (
            <NavLink to="/admin" className={navClass}>Admin</NavLink>
          )}
          <span className="ml-2 hidden text-sm text-slate-400 sm:inline">{user?.displayName}</span>
          <NavLink to="/profile" className={navClass}>Profile</NavLink>
          <button type="button" onClick={logout} className="rounded-lg border border-slate-700 px-3 py-2 text-sm">
            Sign out
          </button>
        </nav>
      </header>
      <main className="mx-auto max-w-6xl px-5 py-8">
        {profileError && (
          <div className="mb-6">
            <ErrorState
              title="Unable to load your account permissions"
              message={profileError}
            />
          </div>
        )}
        <Outlet />
      </main>
    </div>
  )
}

import { useState } from 'react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from '../../features/auth/useAuth'
import { ErrorState } from '../feedback/ErrorState'
import { listNotifications, markNotificationRead } from '../../services/api/notifications'

export function AppLayout() {
  const { user, signOut, profileError } = useAuth()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const notifications = useQuery({
    queryKey: ['notifications', user?.userId],
    queryFn: listNotifications,
    refetchInterval: 30000,
    refetchOnWindowFocus: true,
  })
  const markRead = useMutation({
    mutationFn: markNotificationRead,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['notifications', user?.userId] }),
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
          <NavLink to="/organizations/apply" className={navClass}>Register organization</NavLink>
          <div className="relative">
            <button
              type="button"
              aria-label="Notifications"
              aria-expanded={notificationsOpen}
              onClick={() => setNotificationsOpen((open) => !open)}
              className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-slate-300 hover:bg-slate-800"
            >
              <span>Notifications</span>
              {(notifications.data?.items || []).filter((item) => !item.read_at).length > 0 && (
                <span className="rounded-full bg-cyan-400 px-2 py-0.5 text-xs font-bold text-slate-950">
                {notifications.data.items.filter((item) => !item.read_at).length}
                </span>
              )}
            </button>
            {notificationsOpen && (
              <div className="absolute right-0 z-20 mt-2 w-80 max-w-[calc(100vw-2.5rem)] rounded-xl border border-slate-700 bg-slate-900 p-3 shadow-xl">
                <h2 className="px-2 py-1 text-sm font-semibold">Recent notifications</h2>
                {notifications.isLoading && (
                  <p className="px-2 py-3 text-sm text-slate-400">Checking for matches...</p>
                )}
                {notifications.error && (
                  <p role="alert" className="px-2 py-3 text-sm text-red-300">
                    {notifications.error.message}
                  </p>
                )}
                {notifications.data?.items.length === 0 && (
                  <p className="px-2 py-3 text-sm text-slate-400">
                    No relevant matches yet. We&apos;ll keep checking.
                  </p>
                )}
                <ul className="max-h-72 overflow-y-auto">
                  {notifications.data?.items.map((notification) => (
                    <li key={notification.notification_id}>
                      <NavLink
                        to={notification.resource_path}
                        onClick={() => {
                          if (!notification.read_at) {
                            markRead.mutate(notification.notification_id)
                          }
                          setNotificationsOpen(false)
                        }}
                        className="block rounded-lg px-2 py-3 hover:bg-slate-800"
                      >
                        <span className={`block text-sm font-medium ${notification.read_at ? 'text-slate-300' : 'text-cyan-200'}`}>
                          {notification.title}
                        </span>
                        <span className="mt-1 block text-xs text-slate-400">{notification.body}</span>
                      </NavLink>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          <NavLink to="/claims" className={navClass}>My claims</NavLink>
          {['VENUE_ADMIN', 'ORGANIZATION_ADMIN', 'ORGANIZATION_STAFF', 'CUSTODIAN'].includes(user?.role) && (
            <NavLink to="/admin" className={navClass}>Organization dashboard</NavLink>
          )}
          {user?.role === 'PLATFORM_ADMIN' && (
            <NavLink to="/platform-admin/organizations" className={navClass}>
              Review organizations
            </NavLink>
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

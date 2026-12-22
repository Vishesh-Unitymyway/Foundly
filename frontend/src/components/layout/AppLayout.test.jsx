import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { listNotifications } from '../../services/api/notifications'
import { useAuth } from '../../features/auth/useAuth'
import { AppLayout } from './AppLayout'

vi.mock('../../features/auth/useAuth', () => ({
  useAuth: vi.fn(),
}))

vi.mock('../../services/api/notifications', () => ({
  listNotifications: vi.fn(),
  markNotificationRead: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('AppLayout match notifications', () => {
  it('offers organization registration without granting member Platform Admin access', () => {
    useAuth.mockReturnValue({
      user: { userId: 'member-1', displayName: 'Member', role: 'MEMBER' },
      signOut: vi.fn(),
      profileError: null,
    })
    listNotifications.mockResolvedValue({ items: [] })
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/dashboard']}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/dashboard" element={<p>Dashboard content</p>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(screen.getByRole('link', { name: 'Register organization' }))
      .toHaveAttribute('href', '/organizations/apply')
    expect(screen.queryByRole('link', { name: 'Review organizations' })).not.toBeInTheDocument()
  })

  it('shows a notification that opens the matching report', async () => {
    const user = userEvent.setup()
    useAuth.mockReturnValue({
      user: { userId: 'member-1', displayName: 'Member' },
      signOut: vi.fn(),
      profileError: null,
    })
    listNotifications.mockResolvedValue({ items: [
      {
        notification_id: 'notification-1',
        title: 'A potential Lost & Found match is ready',
        body: 'Review the public details.',
        resource_path: '/reports/lost-1',
        read_at: null,
      },
    ] })
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/dashboard']}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/dashboard" element={<p>Dashboard content</p>} />
              <Route path="/reports/:reportId" element={<p>Report details</p>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    await user.click(await screen.findByRole('button', { name: 'Notifications' }))
    const matchLink = await screen.findByRole('link', {
      name: /A potential Lost & Found match is ready/,
    })
    expect(matchLink).toHaveAttribute('href', '/reports/lost-1')
  })
})

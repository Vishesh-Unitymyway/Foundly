import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { listMyMatchNotifications } from '../../services/api/matches'
import { useAuth } from '../../features/auth/useAuth'
import { AppLayout } from './AppLayout'

vi.mock('../../features/auth/useAuth', () => ({
  useAuth: vi.fn(),
}))

vi.mock('../../services/api/matches', () => ({
  listMyMatchNotifications: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('AppLayout match notifications', () => {
  it('shows a notification that opens the matching report', async () => {
    const user = userEvent.setup()
    useAuth.mockReturnValue({
      user: { displayName: 'Member' },
      signOut: vi.fn(),
      profileError: null,
    })
    listMyMatchNotifications.mockResolvedValue([
      {
        match_id: 'match-1',
        report_id: 'lost-1',
        counterpart_report_id: 'found-1',
        counterpart_report_type: 'FOUND',
        counterpart_category: 'backpack',
        score: 0.82,
        label: 'Strong candidate',
        created_at: '2026-12-17T10:00:00Z',
      },
    ])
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

    await user.click(await screen.findByRole('button', { name: 'Match notifications' }))
    const matchLink = await screen.findByRole('link', {
      name: /Strong candidate · backpack/,
    })
    expect(matchLink).toHaveAttribute('href', '/reports/lost-1')
  })
})

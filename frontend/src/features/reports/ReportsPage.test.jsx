import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { listMyReports } from '../../services/api/reports'
import { useAuth } from '../auth/useAuth'
import { ReportsPage } from './ReportsPage'

vi.mock('../../services/api/reports', () => ({
  listMyReports: vi.fn(),
}))

vi.mock('../auth/useAuth', () => ({
  useAuth: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('ReportsPage', () => {
  it('separates the user’s lost and found reports', async () => {
    useAuth.mockReturnValue({ user: { userId: 'member-1' } })
    listMyReports.mockResolvedValue({
      items: [
        {
          report_id: 'lost-1',
          report_type: 'LOST',
          category: 'backpack',
          status: 'ACTIVE',
          public_description: 'Black backpack lost at the library',
        },
        {
          report_id: 'found-1',
          report_type: 'FOUND',
          category: 'wallet',
          status: 'REPORTED',
          public_description: 'Brown wallet handed in at reception',
        },
      ],
    })
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <ReportsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Black backpack lost at the library')).toBeInTheDocument()
    expect(screen.getByText('Brown wallet handed in at reception')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Lost item reports' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Found item reports' })).toBeInTheDocument()
  })
})

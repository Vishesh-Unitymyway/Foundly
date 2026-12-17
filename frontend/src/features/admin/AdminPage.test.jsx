import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { listAdminClaims } from '../../services/api/admin'
import { useAuth } from '../auth/useAuth'
import { AdminPage } from './AdminPage'

vi.mock('../../services/api/admin', () => ({
  completeHandover: vi.fn(),
  confirmCustody: vi.fn(),
  createHandover: vi.fn(),
  listAdminClaims: vi.fn(),
  reviewClaim: vi.fn(),
}))

vi.mock('../auth/useAuth', () => ({
  useAuth: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('AdminPage custody workflow', () => {
  it('keeps custody controls available when there are no claims', async () => {
    useAuth.mockReturnValue({ user: { userId: 'admin-1' } })
    listAdminClaims.mockResolvedValue([])
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <AdminPage />
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Found item custody and handover')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Confirm custody' })).toBeInTheDocument()
    expect(screen.getByText('No claims to review')).toBeInTheDocument()
  })
})

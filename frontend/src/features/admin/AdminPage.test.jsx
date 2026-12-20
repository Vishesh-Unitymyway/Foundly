import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  listAdminClaims,
  listOrganizationMatches,
  listOrganizationReports,
} from '../../services/api/admin'
import { useAuth } from '../auth/useAuth'
import { AdminPage } from './AdminPage'

vi.mock('../../services/api/admin', () => ({
  completeHandover: vi.fn(),
  confirmCustody: vi.fn(),
  createHandover: vi.fn(),
  listAdminClaims: vi.fn(),
  listOrganizationMatches: vi.fn(),
  listOrganizationReports: vi.fn(),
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
    listOrganizationMatches.mockResolvedValue([])
    listOrganizationReports.mockResolvedValue([])
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AdminPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(await screen.findByText('Found item custody and handover')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Confirm custody' })).toBeInTheDocument()
    expect(screen.getByText('No claims to review')).toBeInTheDocument()
  })

  it('shows reports returned for the signed-in organization account', async () => {
    useAuth.mockReturnValue({ user: { userId: 'org-admin-1' } })
    listAdminClaims.mockResolvedValue([])
    listOrganizationMatches.mockResolvedValue([])
    listOrganizationReports.mockResolvedValue([
      {
        report_id: 'report-1',
        venue_id: 'campus-main',
        report_type: 'FOUND',
        status: 'REPORTED',
        category: 'backpack',
        public_description: 'Black backpack with a red keychain',
        approximate_colour: 'black',
        brand: 'Example',
        distinctive_features: ['red keychain'],
        location_zone: 'Library',
        reported_time_range: { approximate: 'Around 2 PM' },
        image_object_keys: ['private/object-key'],
      },
    ])
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <AdminPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(await screen.findByRole('heading', { name: 'Organization dashboard' })).toBeInTheDocument()
    expect(screen.getByText('Black backpack with a red keychain')).toBeInTheDocument()
    expect(screen.getByText('red keychain')).toBeInTheDocument()
    expect(screen.getByText('Around 2 PM')).toBeInTheDocument()
    expect(screen.getByText('1 uploaded')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View report' })).toHaveAttribute(
      'href',
      '/reports/report-1',
    )
  })
})

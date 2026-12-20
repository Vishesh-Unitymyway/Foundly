import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { getReport } from '../../services/api/reports'
import { listReportMatches } from '../../services/api/matches'
import { ReportDetailPage } from './ReportDetailPage'

vi.mock('../auth/useAuth', () => ({
  useAuth: vi.fn(),
}))

vi.mock('../../services/api/reports', () => ({
  cancelReport: vi.fn(),
  getReport: vi.fn(),
}))

vi.mock('../../services/api/matches', () => ({
  listReportMatches: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('ReportDetailPage matches', () => {
  it('lets a lost-item owner open a found match and submit a private claim', async () => {
    useAuth.mockReturnValue({ user: { userId: 'owner-1' } })
    getReport.mockResolvedValue({
      report_id: 'lost-1',
      report_type: 'LOST',
      status: 'ACTIVE',
      category: 'backpack',
      public_description: 'Black backpack with a red keychain',
    })
    listReportMatches.mockResolvedValue([
      {
        match_id: 'match-1',
        label: 'Strong candidate',
        score: 0.9,
        explanation: 'Matching category and visible details.',
        counterpart_report: {
          report_id: 'found-1',
          report_type: 'FOUND',
          category: 'backpack',
          public_description: 'Black backpack handed in at reception',
          approximate_colour: 'black',
          location_zone: 'reception',
        },
      },
    ])
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/reports/lost-1']}>
          <Routes>
            <Route path="/reports/:reportId" element={<ReportDetailPage />} />
            <Route path="/found-reports/:reportId/claim" element={<p>Private claim form</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )

    const viewFoundItem = await screen.findByRole('link', { name: 'View found item' })
    const submitClaim = screen.getByRole('link', { name: 'Submit ownership claim' })

    expect(viewFoundItem).toHaveAttribute('href', '/reports/found-1')
    expect(submitClaim).toHaveAttribute(
      'href',
      '/found-reports/found-1/claim?lost_report_id=lost-1',
    )
    expect(screen.getByText(/Finder contact details are kept private/)).toBeInTheDocument()
  })
})

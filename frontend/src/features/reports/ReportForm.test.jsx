import { MemoryRouter } from 'react-router-dom'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createReport } from '../../services/api/reports'
import { ReportForm } from './ReportForm'

vi.mock('../../services/api/reports', () => ({
  createReport: vi.fn(),
}))

vi.mock('../../services/api/uploads', () => ({
  uploadReportImage: vi.fn(),
}))

vi.mock('../../services/api/organizations', () => ({
  listVerifiedOrganizations: vi.fn().mockResolvedValue({
    items: [{
      organization_id: 'demo-parul-university',
      name: 'Parul University',
      organization_type: 'University',
      city: 'Parul',
      venues: [{ venue_id: 'campus-main', name: 'Main Campus' }],
    }],
    next_token: null,
  }),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function renderReportForm() {
  return render(
    <MemoryRouter>
      <ReportForm reportType="LOST" />
    </MemoryRouter>,
  )
}

async function selectOrganizationAndVenue(user) {
  await screen.findByRole('option', { name: /Parul University/ })
  await user.selectOptions(
    await screen.findByLabelText('Organization'),
    'demo-parul-university',
  )
  await user.selectOptions(await screen.findByLabelText('Venue'), 'campus-main')
}

describe('ReportForm validation', () => {
  it('explains missing required information before making an API request', async () => {
    const user = userEvent.setup()
    renderReportForm()

    await selectOrganizationAndVenue(user)
    await user.type(screen.getByLabelText('Item name'), 'Black backpack')
    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    expect(screen.getByText('Choose a category.')).toBeInTheDocument()
    expect(screen.getByText('Add at least 10 characters to describe the item.')).toBeInTheDocument()
    expect(createReport).not.toHaveBeenCalled()
  })

  it('rejects more distinctive features than the API accepts', async () => {
    const user = userEvent.setup()
    renderReportForm()

    await selectOrganizationAndVenue(user)
    await user.type(screen.getByLabelText('Item name'), 'Brown wallet')
    await user.selectOptions(screen.getByLabelText('Category'), 'wallet')
    await user.type(
      screen.getByLabelText('Public description'),
      'A brown leather wallet with a visible logo',
    )
    await user.type(
      screen.getByLabelText('Distinctive features'),
      Array.from({ length: 21 }, (_, index) => `feature ${index + 1}`).join(', '),
    )
    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    expect(screen.getByText('List no more than 20 distinctive features.')).toBeInTheDocument()
    expect(createReport).not.toHaveBeenCalled()
  })

  it('rejects a distinctive feature longer than the API accepts', async () => {
    const user = userEvent.setup()
    renderReportForm()

    await selectOrganizationAndVenue(user)
    await user.type(screen.getByLabelText('Item name'), 'Brown wallet')
    await user.selectOptions(screen.getByLabelText('Category'), 'wallet')
    await user.type(
      screen.getByLabelText('Public description'),
      'A brown leather wallet with a visible logo',
    )
    await user.type(screen.getByLabelText('Distinctive features'), 'x'.repeat(129))
    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    expect(screen.getByText('Keep each feature to 128 characters or fewer.')).toBeInTheDocument()
    expect(createReport).not.toHaveBeenCalled()
  })

  it('requires an organization to be selected before creating a report', async () => {
    const user = userEvent.setup()
    renderReportForm()

    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    expect(await screen.findByText('Choose a verified organization.')).toBeInTheDocument()
    expect(createReport).not.toHaveBeenCalled()
  })

  it('submits the selected organization instead of a hardcoded venue', async () => {
    const user = userEvent.setup()
    createReport.mockResolvedValue({ report_id: 'report-1' })
    renderReportForm()

    await selectOrganizationAndVenue(user)
    await user.type(screen.getByLabelText('Item name'), 'Brown wallet')
    await user.selectOptions(screen.getByLabelText('Category'), 'wallet')
    await user.type(
      screen.getByLabelText('Public description'),
      'A brown leather wallet with a visible logo',
    )
    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    await vi.waitFor(() => {
      expect(createReport).toHaveBeenCalledWith(
        expect.objectContaining({
          organization_id: 'demo-parul-university',
          venue_id: 'campus-main',
          report_type: 'LOST',
          item_name: 'Brown wallet',
        }),
        expect.any(String),
      )
    })
  })
})

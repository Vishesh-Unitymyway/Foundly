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

vi.mock('../../services/api/venues', () => ({
  listVenues: vi.fn().mockResolvedValue({
    items: [{ venue_id: 'campus-main', name: 'Main Campus' }],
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

describe('ReportForm validation', () => {
  it('explains missing required information before making an API request', async () => {
    const user = userEvent.setup()
    renderReportForm()

    await screen.findByRole('option', { name: 'Main Campus' })
    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    expect(screen.getByText('Choose a category.')).toBeInTheDocument()
    expect(screen.getByText('Add at least 10 characters to describe the item.')).toBeInTheDocument()
    expect(createReport).not.toHaveBeenCalled()
  })

  it('rejects more distinctive features than the API accepts', async () => {
    const user = userEvent.setup()
    renderReportForm()

    await screen.findByRole('option', { name: 'Main Campus' })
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

    await screen.findByRole('option', { name: 'Main Campus' })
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

    await screen.findByRole('option', { name: 'Main Campus' })
    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    expect(await screen.findByText('Choose an organization.')).toBeInTheDocument()
    expect(createReport).not.toHaveBeenCalled()
  })

  it('submits the selected organization instead of a hardcoded venue', async () => {
    const user = userEvent.setup()
    createReport.mockResolvedValue({ report_id: 'report-1' })
    renderReportForm()

    await user.selectOptions(await screen.findByLabelText('Organization'), 'campus-main')
    await user.selectOptions(screen.getByLabelText('Category'), 'wallet')
    await user.type(
      screen.getByLabelText('Public description'),
      'A brown leather wallet with a visible logo',
    )
    await user.click(screen.getByRole('button', { name: 'Submit lost report' }))

    await vi.waitFor(() => {
      expect(createReport).toHaveBeenCalledWith(
        expect.objectContaining({ venue_id: 'campus-main', report_type: 'LOST' }),
        expect.any(String),
      )
    })
  })
})

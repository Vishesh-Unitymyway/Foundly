import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { verifyOrganizationEmail } from '../../services/api/organizationApplications'
import { VerifyOrganizationEmailPage } from './VerifyOrganizationEmailPage'

vi.mock('../../services/api/organizationApplications', () => ({
  verifyOrganizationEmail: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('organization email verification', () => {
  it('submits the single-use token only after explicit user action', async () => {
    const user = userEvent.setup()
    verifyOrganizationEmail.mockResolvedValue({
      status: 'PENDING_VERIFICATION',
      admin_notification_sent: true,
    })
    render(
      <MemoryRouter
        initialEntries={[
          '/organizations/verify-email?application_id=application-1&token=single-use-token',
        ]}
      >
        <VerifyOrganizationEmailPage />
      </MemoryRouter>,
    )

    expect(verifyOrganizationEmail).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Verify official email' }))

    expect(await screen.findByRole('heading', { name: 'Email verified' })).toBeInTheDocument()
    expect(verifyOrganizationEmail).toHaveBeenCalledWith(
      'application-1',
      'single-use-token',
    )
    expect(screen.getByText('The review team has been notified.')).toBeInTheDocument()
    expect(screen.getByText(/not approved automatically/)).toBeInTheDocument()
  })

  it('explains that failed admin notification does not block the protected review queue', async () => {
    const user = userEvent.setup()
    verifyOrganizationEmail.mockResolvedValue({
      status: 'PENDING_VERIFICATION',
      admin_notification_sent: false,
    })
    render(
      <MemoryRouter
        initialEntries={[
          '/organizations/verify-email?application_id=application-1&token=single-use-token',
        ]}
      >
        <VerifyOrganizationEmailPage />
      </MemoryRouter>,
    )

    await user.click(screen.getByRole('button', { name: 'Verify official email' }))

    expect(await screen.findByRole('heading', { name: 'Email verified' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(
      'The application remains available in the protected Platform Admin review queue',
    )
  })

  it('rejects incomplete verification links without a request', async () => {
    render(
      <MemoryRouter initialEntries={['/organizations/verify-email']}>
        <VerifyOrganizationEmailPage />
      </MemoryRouter>,
    )
    await userEvent.setup().click(screen.getByRole('button', { name: 'Verify official email' }))
    expect(screen.getByRole('alert')).toHaveTextContent(
      'This verification link is incomplete.',
    )
    expect(verifyOrganizationEmail).not.toHaveBeenCalled()
  })
})

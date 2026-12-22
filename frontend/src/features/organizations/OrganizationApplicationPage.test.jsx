import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  submitOrganizationApplication,
  uploadOrganizationDocument,
} from '../../services/api/organizationApplications'
import { useAuth } from '../auth/useAuth'
import { OrganizationApplicationPage } from './OrganizationApplicationPage'

vi.mock('../../services/api/organizationApplications', () => ({
  resendOrganizationEmailVerification: vi.fn(),
  submitOrganizationApplication: vi.fn(),
  uploadOrganizationDocument: vi.fn(),
}))

vi.mock('../auth/useAuth', () => ({ useAuth: vi.fn() }))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function renderApplicationPage(user = { email: 'rep@northvalley.edu', emailVerified: true }) {
  useAuth.mockReturnValue({ user })
  return render(
    <MemoryRouter>
      <OrganizationApplicationPage />
    </MemoryRouter>,
  )
}

describe('organization application form', () => {
  it('prefills and locks the verified Foundly account email', () => {
    renderApplicationPage()
    const email = screen.getByLabelText(/^Official email/)

    expect(email).toHaveValue('rep@northvalley.edu')
    expect(email).toHaveAttribute('readonly')
    expect(screen.getByText(
      'This must be the verified official email associated with your Foundly account.',
    )).toBeInTheDocument()
  })

  it.each([false, 'false'])(
    'prevents submission when the account email is unverified (%s)',
    async (emailVerified) => {
      const user = userEvent.setup({ applyAccept: false })
      const { container } = renderApplicationPage({
        email: 'rep@northvalley.edu',
        emailVerified,
      })

      expect(screen.getByRole('alert')).toHaveTextContent(
        'Your Foundly account email is not verified.',
      )
      expect(screen.getByRole('button', {
        name: 'Submit organization application',
      })).toBeDisabled()

      await user.click(screen.getByRole('button', {
        name: 'Submit organization application',
      }))
      fireEvent.submit(container.querySelector('form'))
      expect(await screen.findByText(
        'Verify your Foundly account email before submitting an organization application.',
      )).toBeInTheDocument()
      expect(uploadOrganizationDocument).not.toHaveBeenCalled()
      expect(submitOrganizationApplication).not.toHaveBeenCalled()
    },
  )

  it('explains invalid document types before uploading', async () => {
    const user = userEvent.setup({ applyAccept: false })
    renderApplicationPage()
    expect(screen.getByLabelText(/^Official email/)).toHaveValue('rep@northvalley.edu')
    const file = new File(['not a registration document'], 'notes.txt', {
      type: 'text/plain',
    })

    await user.upload(screen.getByLabelText(/Verification documents/), file)

    expect(screen.getByRole('alert')).toHaveTextContent(
      'notes.txt must be a non-empty PDF, JPEG, or PNG no larger than 10 MB.',
    )
    expect(uploadOrganizationDocument).not.toHaveBeenCalled()
    expect(submitOrganizationApplication).not.toHaveBeenCalled()
  })

  it('uploads supporting documents and submits the verified representative details', async () => {
    const user = userEvent.setup({ applyAccept: false })
    uploadOrganizationDocument.mockResolvedValue({
      object_key: 'organization-submissions/user-1/registration.pdf',
      filename: 'registration.pdf',
    })
    submitOrganizationApplication.mockResolvedValue({
      application: {
        application_id: 'application-1',
        organization_name: 'North Valley University',
        official_email: 'rep@northvalley.edu',
      },
      verification_email_sent: true,
    })
    renderApplicationPage()

    await user.type(screen.getByLabelText('Organization name'), 'North Valley University')
    await user.selectOptions(screen.getByLabelText('Organization type'), 'University or college')
    expect(screen.getByLabelText('Organization type')).toHaveValue('University or college')
    await user.type(screen.getByLabelText('Authorized representative'), 'Avery Representative')
    await user.type(screen.getByLabelText('Designation'), 'Student Services Director')
    await user.type(screen.getByLabelText('Contact phone'), '+1 555 010 1234')
    await user.type(screen.getByLabelText('Street address'), '12 University Way')
    await user.type(screen.getByLabelText('City'), 'North Valley')
    await user.type(screen.getByLabelText('State or region'), 'California')
    await user.type(
      screen.getByLabelText('Organization description'),
      'A university requesting a verified lost-and-found profile.',
    )
    const file = new File(['%PDF-1.7'], 'registration.pdf', {
      type: 'application/pdf',
    })
    await user.upload(screen.getByLabelText(/Verification documents/), file)
    expect(document.querySelector('form').checkValidity()).toBe(true)
    await user.click(screen.getByRole('button', { name: 'Submit organization application' }))

    expect(await screen.findByText('Application received')).toBeInTheDocument()
    expect(uploadOrganizationDocument).toHaveBeenCalledWith(file)
    expect(submitOrganizationApplication).toHaveBeenCalledWith(
      expect.objectContaining({
        official_email: 'rep@northvalley.edu',
        representative_name: 'Avery Representative',
        documents: [
          {
            object_key: 'organization-submissions/user-1/registration.pdf',
            filename: 'registration.pdf',
          },
        ],
      }),
    )
    expect(screen.getByRole('status')).toHaveTextContent(
      'A verification email was sent to rep@northvalley.edu.',
    )
    expect(screen.getByText(/Platform Admin review begins only after official email verification/))
      .toBeInTheDocument()
  })
})

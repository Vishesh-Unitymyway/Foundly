import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchAuthSession } from 'aws-amplify/auth'
import { getMyProfile } from '../../services/api/profile'
import { AuthProvider } from './AuthContext'
import { useAuth } from './useAuth'

vi.mock('aws-amplify/auth', () => ({ fetchAuthSession: vi.fn() }))
vi.mock('../../services/api/profile', () => ({ getMyProfile: vi.fn() }))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function AuthenticatedEmailStatus() {
  const { user, isRestoring } = useAuth()
  if (isRestoring) return <p>Restoring</p>
  return <p>Email verified: {String(user?.emailVerified)}</p>
}

describe('Cognito email verification claim', () => {
  it.each([
    [true, true],
    ['true', true],
    [false, false],
    ['false', false],
    [undefined, false],
  ])('normalizes email_verified=%s to %s', async (claim, expected) => {
    fetchAuthSession.mockResolvedValue({
      tokens: {
        idToken: {
          payload: {
            sub: 'user-1',
            email: 'rep@northvalley.edu',
            email_verified: claim,
          },
        },
      },
    })
    getMyProfile.mockResolvedValue({
      application_role: 'MEMBER',
      authorised_venue_ids: [],
    })
    const queryClient = new QueryClient()

    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <AuthenticatedEmailStatus />
        </AuthProvider>
      </QueryClientProvider>,
    )

    await waitFor(() => {
      expect(screen.getByText(`Email verified: ${expected}`)).toBeInTheDocument()
    })
  })
})

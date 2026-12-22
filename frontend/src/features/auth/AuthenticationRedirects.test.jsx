import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { cognitoConfirmSignUp, cognitoSignIn, cognitoSignUp } from '../../services/auth/cognito'
import { useAuth } from './useAuth'
import { SignInPage } from './SignInPage'
import { SignUpPage } from './SignUpPage'

vi.mock('./useAuth', () => ({ useAuth: vi.fn() }))
vi.mock('../../services/auth/cognito', () => ({
  cognitoConfirmSignUp: vi.fn(),
  cognitoResendSignUpCode: vi.fn(),
  cognitoSignIn: vi.fn(),
  cognitoSignUp: vi.fn(),
}))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

function CurrentPath() {
  const location = useLocation()
  return <p>Current route: {location.pathname}</p>
}

function renderAuthRoutes(initialEntry, authState) {
  useAuth.mockReturnValue({
    isAuthenticated: false,
    isRestoring: false,
    syncCognitoSession: vi.fn().mockResolvedValue(undefined),
    ...authState,
  })
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <Routes>
        <Route path="/signin" element={<SignInPage />} />
        <Route path="/signup" element={<SignUpPage />} />
        <Route path="/organizations/apply" element={<CurrentPath />} />
        <Route path="/dashboard" element={<CurrentPath />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('authentication destination redirects', () => {
  it('preserves the protected destination through account creation and confirmation', async () => {
    const user = userEvent.setup()
    cognitoSignUp.mockResolvedValue(undefined)
    cognitoConfirmSignUp.mockResolvedValue(undefined)
    cognitoSignIn.mockResolvedValue(undefined)
    renderAuthRoutes(
      {
        pathname: '/signin',
        state: { from: '/organizations/apply' },
      },
    )

    await user.click(screen.getByRole('link', { name: 'Create account' }))
    await user.type(screen.getByLabelText('Display name'), 'Avery Representative')
    await user.type(screen.getByLabelText('Email'), 'rep@northvalley.edu')
    await user.type(screen.getByLabelText('Password'), 'StrongPass1!')
    await user.click(screen.getByRole('button', { name: 'Create account' }))
    await screen.findByText('A verification code was sent to your email.')
    await user.type(screen.getByLabelText('6-digit verification code'), '123456')
    await user.click(screen.getByRole('button', { name: 'Verify and sign in' }))

    expect(await screen.findByText('Current route: /organizations/apply')).toBeInTheDocument()
    expect(cognitoConfirmSignUp).toHaveBeenCalledWith('rep@northvalley.edu', '123456')
    expect(cognitoSignIn).toHaveBeenCalledWith('rep@northvalley.edu', 'StrongPass1!')
  })

  it.each(['/signin', '/signup'])(
    'sends an already-authenticated user from %s to the saved destination',
    async (path) => {
      renderAuthRoutes(
        { pathname: path, state: { from: '/organizations/apply' } },
        { isAuthenticated: true },
      )

      expect(await screen.findByText('Current route: /organizations/apply')).toBeInTheDocument()
    },
  )

  it('sends an already-authenticated user to the dashboard without a saved destination', async () => {
    renderAuthRoutes('/signin', { isAuthenticated: true })

    expect(await screen.findByText('Current route: /dashboard')).toBeInTheDocument()
  })
})

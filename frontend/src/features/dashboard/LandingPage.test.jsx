import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { LandingPage } from './LandingPage'

vi.mock('../auth/useAuth', () => ({ useAuth: vi.fn() }))

afterEach(() => {
  cleanup()
  vi.clearAllMocks()
})

describe('landing page organization registration entry point', () => {
  it('links to the existing protected organization application route', () => {
    useAuth.mockReturnValue({ isAuthenticated: false, isRestoring: false })
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>,
    )

    expect(screen.getByRole('link', { name: 'Register your organization' }))
      .toHaveAttribute('href', '/organizations/apply')
  })
})

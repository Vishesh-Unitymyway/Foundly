import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ProtectedRoute } from '../features/auth/ProtectedRoute'
import { AuthProvider } from '../features/auth/AuthContext'

describe('authentication route protection', () => {
  it('redirects unauthenticated users to sign in', async () => {
    localStorage.clear()
    const queryClient = new QueryClient()
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/dashboard']}>
          <AuthProvider>
            <Routes>
              <Route element={<ProtectedRoute />}>
                <Route path="/dashboard" element={<p>Welcome</p>} />
              </Route>
              <Route path="/signin" element={<p>Sign in page</p>} />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await waitFor(() => {
      expect(screen.getByText('Sign in page')).toBeInTheDocument()
    })
  })
})

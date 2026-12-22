import { useCallback, useEffect, useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { AuthContext } from './authContextValue'
import { cognitoSignOut } from '../../services/auth/cognito'
import { fetchAuthSession } from 'aws-amplify/auth'
import { getMyProfile } from '../../services/api/profile'
const STORAGE_KEY = 'foundly-demo-session'

function readSession() {
  if (import.meta.env.VITE_MOCK_AUTH_ENABLED !== 'true') return null
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY))
  } catch {
    return null
  }
}

export function AuthProvider({ children }) {
  const queryClient = useQueryClient()
  const [user, setUser] = useState(readSession)
  const [profileError, setProfileError] = useState('')
  const [isRestoring, setIsRestoring] = useState(
    import.meta.env.VITE_MOCK_AUTH_ENABLED !== 'true',
  )
  const syncCognitoSession = useCallback(async () => {
    if (import.meta.env.VITE_MOCK_AUTH_ENABLED === 'true') return
    try {
      const session = await fetchAuthSession()
      const payload = session.tokens?.idToken?.payload
      if (!payload?.sub) {
        setUser(null)
        return
      }
      const authenticatedUser = {
        userId: payload.sub,
        email: payload.email,
        emailVerified: payload.email_verified === true
          || (typeof payload.email_verified === 'string'
            && payload.email_verified.toLowerCase() === 'true'),
        displayName: payload.name || payload.email,
        role: 'MEMBER',
        authorisedVenueIds: [],
      }
      setUser(authenticatedUser)
      try {
        const profile = await getMyProfile()
        setUser({
          ...authenticatedUser,
          role: profile.application_role,
          authorisedVenueIds: profile.authorised_venue_ids,
        })
        setProfileError('')
      } catch (error) {
        setProfileError(error.message)
      }
    } catch {
      setUser(null)
    } finally {
      setIsRestoring(false)
    }
  }, [])

  useEffect(() => {
    syncCognitoSession()
  }, [syncCognitoSession])

  const signInAsDemoMember = useCallback((email, role = 'MEMBER') => {
    if (import.meta.env.VITE_MOCK_AUTH_ENABLED !== 'true') {
      throw new Error('Demo authentication is disabled')
    }
    const session = {
      userId: 'demo-member',
      email,
      displayName: 'Demo Member',
      role,
    }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
    setUser(session)
  }, [])

  const signOut = useCallback(() => {
    cognitoSignOut().catch(() => undefined)
    localStorage.removeItem(STORAGE_KEY)
    queryClient.clear()
    setUser(null)
  }, [queryClient])

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      signInAsDemoMember,
      signOut,
      syncCognitoSession,
      isRestoring,
      profileError,
    }),
    [user, isRestoring, profileError, signInAsDemoMember, signOut, syncCognitoSession],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}


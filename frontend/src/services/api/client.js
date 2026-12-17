const baseUrl = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')
import { fetchAuthSession } from 'aws-amplify/auth'

export async function apiRequest(path, options = {}) {
  let authorizationHeaders = {}
  if (import.meta.env.VITE_MOCK_AUTH_ENABLED !== 'true') {
    try {
      const session = await fetchAuthSession()
      const token = session.tokens?.idToken?.toString()
      if (token) authorizationHeaders = { Authorization: `Bearer ${token}` }
    } catch {
      authorizationHeaders = {}
    }
  }

  let demoSession = null
  if (import.meta.env.VITE_MOCK_AUTH_ENABLED === 'true') {
    try {
      demoSession = JSON.parse(localStorage.getItem('foundly-demo-session'))
    } catch {
      demoSession = null
    }
  }

  let response
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers: {
        Accept: 'application/json',
        ...authorizationHeaders,
        ...(demoSession
          ? {
              'X-Demo-User-Id': demoSession.userId,
              'X-Demo-User-Email': demoSession.email,
              'X-Demo-User-Role': demoSession.role,
            }
          : {}),
        ...options.headers,
      },
    })
  } catch {
    throw new Error(
      `Unable to reach FOUNDLY API at ${baseUrl}. Check your internet connection and API availability.`,
    )
  }

  if (!response.ok) {
    let payload = null
    try {
      payload = await response.json()
    } catch {
      payload = null
    }
    const validationMessages = Array.isArray(payload?.detail)
      ? payload.detail.map((detail) => detail?.msg).filter((message) => typeof message === 'string')
      : []
    const statusMessage = response.status === 401
      ? 'Your sign-in has expired. Please sign in again and retry.'
      : response.status === 403
        ? 'You do not have permission to complete this request.'
        : `We could not complete your request (server error ${response.status}). Please try again.`
    const message = payload?.error?.message
      || (validationMessages.length
        ? `Please check the information you entered: ${validationMessages.join('; ')}.`
        : statusMessage)
    throw new Error(message)
  }

  return response.json()
}

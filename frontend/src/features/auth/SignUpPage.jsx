import { useState } from 'react'
import { z } from 'zod'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { AuthShell } from './AuthShell'
import {
  cognitoConfirmSignUp,
  cognitoResendSignUpCode,
  cognitoSignIn,
  cognitoSignUp,
} from '../../services/auth/cognito'
import { useAuth } from './useAuth'

const signUpSchema = z.object({
  displayName: z.string().trim().min(2, 'Enter your display name').max(80),
  email: z.email('Enter a valid email address'),
  password: z
    .string()
    .min(8, 'Password must be at least 8 characters')
    .regex(/[A-Z]/, 'Include one uppercase letter')
    .regex(/[a-z]/, 'Include one lowercase letter')
    .regex(/[0-9]/, 'Include one number')
    .regex(/[^A-Za-z0-9]/, 'Include one special character'),
})

export function SignUpPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const { isAuthenticated, isRestoring, syncCognitoSession } = useAuth()
  const [stage, setStage] = useState('register')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  if (isRestoring) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-950 text-slate-300">
        <p role="status">Restoring your session...</p>
      </main>
    )
  }

  if (isAuthenticated) {
    return <Navigate to={location.state?.from || '/dashboard'} replace />
  }

  const submitRegistration = async (event) => {
    event.preventDefault()
    setError('')
    setNotice('')
    const result = signUpSchema.safeParse({ displayName, email, password })
    if (!result.success) {
      setError(result.error.issues[0]?.message || 'Check your details')
      return
    }

    setBusy(true)
    try {
      await cognitoSignUp(result.data)
      setEmail(result.data.email)
      setStage('confirm')
      setNotice('A verification code was sent to your email.')
    } catch (registrationError) {
      setError(registrationError.message || 'Registration failed')
    } finally {
      setBusy(false)
    }
  }

  const submitConfirmation = async (event) => {
    event.preventDefault()
    setError('')
    setNotice('')
    if (!/^\d{6}$/.test(code)) {
      setError('Enter the 6-digit verification code')
      return
    }

    setBusy(true)
    try {
      await cognitoConfirmSignUp(email, code)
      await cognitoSignIn(email, password)
      await syncCognitoSession()
      navigate(location.state?.from || '/dashboard', { replace: true })
    } catch (confirmationError) {
      setError(confirmationError.message || 'Confirmation failed')
    } finally {
      setBusy(false)
    }
  }

  const resendCode = async () => {
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await cognitoResendSignUpCode(email)
      setNotice('A new verification code was sent.')
    } catch (resendError) {
      setError(resendError.message || 'Could not resend the code')
    } finally {
      setBusy(false)
    }
  }

  if (import.meta.env.VITE_MOCK_AUTH_ENABLED === 'true') {
    return (
      <AuthShell title="Create account">
        <p className="text-slate-300">
          Real Cognito registration is disabled in local demo mode.
        </p>
        <Link to="/signin" state={location.state} className="mt-5 inline-block text-cyan-400">
          Go to sign in
        </Link>
      </AuthShell>
    )
  }

  return (
    <AuthShell title={stage === 'register' ? 'Create account' : 'Verify email'}>
      {notice && (
        <p role="status" className="mb-5 rounded-lg border border-cyan-800 bg-cyan-950/30 p-3 text-sm text-cyan-200">
          {notice}
        </p>
      )}
      {error && (
        <p role="alert" className="mb-5 rounded-lg border border-red-900 bg-red-950/40 p-3 text-sm text-red-300">
          {error}
        </p>
      )}

      {stage === 'register' ? (
        <form onSubmit={submitRegistration} noValidate>
          <label htmlFor="display-name" className="block text-sm font-medium">Display name</label>
          <input
            id="display-name"
            type="text"
            autoComplete="name"
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
          />
          <label htmlFor="signup-email" className="mt-5 block text-sm font-medium">Email</label>
          <input
            id="signup-email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
          />
          <label htmlFor="signup-password" className="mt-5 block text-sm font-medium">Password</label>
          <input
            id="signup-password"
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
          />
          <p className="mt-2 text-xs text-slate-400">
            Use 8 or more characters with uppercase, lowercase, number, and special character.
          </p>
          <button type="submit" disabled={busy} className="mt-5 w-full rounded-lg bg-cyan-400 px-4 py-3 font-semibold text-slate-950 disabled:opacity-60">
            {busy ? 'Creating account...' : 'Create account'}
          </button>
        </form>
      ) : (
        <form onSubmit={submitConfirmation} noValidate>
          <p className="text-sm text-slate-300">{email}</p>
          <label htmlFor="confirmation-code" className="mt-5 block text-sm font-medium">
            6-digit verification code
          </label>
          <input
            id="confirmation-code"
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(event) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
            className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
          />
          <button type="submit" disabled={busy} className="mt-5 w-full rounded-lg bg-cyan-400 px-4 py-3 font-semibold text-slate-950 disabled:opacity-60">
            {busy ? 'Verifying...' : 'Verify and sign in'}
          </button>
          <button type="button" disabled={busy} onClick={resendCode} className="mt-3 w-full rounded-lg border border-slate-700 px-4 py-3 text-slate-200">
            Resend code
          </button>
        </form>
      )}

      <Link to="/signin" state={location.state} className="mt-5 inline-block text-cyan-400">
        Already have an account? Sign in
      </Link>
    </AuthShell>
  )
}

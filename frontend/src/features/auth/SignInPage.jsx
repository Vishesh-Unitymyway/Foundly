import { z } from 'zod'
import { useForm } from 'react-hook-form'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from './useAuth'
import { AuthShell } from './AuthShell'
import { cognitoSignIn } from '../../services/auth/cognito'

const schema = z.object({
  email: z.email('Enter a valid email address'),
  password: z.string().optional(),
})

export function SignInPage() {
  const { isAuthenticated, isRestoring, signInAsDemoMember, syncCognitoSession } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const { register, handleSubmit, setError, formState: { errors, isSubmitting } } = useForm()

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

  const submit = async ({ email, role }) => {
    const result = schema.safeParse({ email })
    if (!result.success) {
      setError('email', { message: result.error.issues[0]?.message })
      return
    }
    try {
      signInAsDemoMember(result.data.email, role || 'MEMBER')
      navigate(location.state?.from || '/dashboard', { replace: true })
    } catch (error) {
      setError('root', { message: error.message })
    }
  }

  if (import.meta.env.VITE_MOCK_AUTH_ENABLED !== 'true') {
    const submitCognito = async (event) => {
      event.preventDefault()
      const form = new FormData(event.currentTarget)
      const email = String(form.get('email') || '')
      const password = String(form.get('password') || '')
      const result = schema.safeParse({ email, password })
      if (!result.success) {
        setError('root', { message: result.error.issues[0]?.message })
        return
      }
      try {
        await cognitoSignIn(email, password)
        await syncCognitoSession()
        navigate(location.state?.from || '/dashboard', { replace: true })
      } catch (error) {
        setError('root', { message: error.message || 'Sign-in failed' })
      }
    }

    return (
      <AuthShell title="Sign in">
        <form onSubmit={submitCognito} noValidate>
          <label htmlFor="email" className="block text-sm font-medium">Email</label>
          <input id="email" name="email" type="email" autoComplete="email" className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3" />
          <label htmlFor="password" className="mt-5 block text-sm font-medium">Password</label>
          <input id="password" name="password" type="password" autoComplete="current-password" className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3" />
          {errors.root && <p className="mt-2 text-sm text-red-400">{errors.root.message}</p>}
          <button type="submit" className="mt-5 w-full rounded-lg bg-cyan-400 px-4 py-3 font-semibold text-slate-950">Sign in</button>
        </form>
        <Link to="/signup" state={location.state} className="mt-4 inline-block text-cyan-400">
          Create account
        </Link>
        <Link to="/" className="ml-4 mt-4 inline-block text-cyan-400">Return home</Link>
      </AuthShell>
    )
  }

  return (
    <AuthShell title="Sign in">
      <p className="mb-5 rounded-lg border border-amber-800 bg-amber-950/30 p-3 text-xs text-amber-200">
        Local development fixture only — not a real authentication system.
      </p>
      <form onSubmit={handleSubmit(submit)} noValidate>
        <label htmlFor="email" className="block text-sm font-medium">Email</label>
        <input id="email" type="email" autoComplete="email" className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3" {...register('email')} />
        {errors.email && <p className="mt-2 text-sm text-red-400">{errors.email.message}</p>}
        {errors.root && <p className="mt-2 text-sm text-red-400">{errors.root.message}</p>}
        <label htmlFor="demo-role" className="mt-5 block text-sm font-medium">Demo role</label>
        <select id="demo-role" className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3" {...register('role')}>
          <option value="MEMBER">Member</option>
          <option value="VENUE_ADMIN">Venue administrator</option>
        </select>
        <button type="submit" disabled={isSubmitting} className="mt-5 w-full rounded-lg bg-cyan-400 px-4 py-3 font-semibold text-slate-950">
          Enter demo workspace
        </button>
      </form>
      <Link to="/signup" state={location.state} className="mt-4 inline-block text-cyan-400">
        Create account
      </Link>
    </AuthShell>
  )
}

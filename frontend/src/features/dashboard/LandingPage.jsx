import { Link } from 'react-router-dom'
import { ApiStatus } from '../system/ApiStatus'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'

export function LandingPage() {
  const { isAuthenticated, isRestoring } = useAuth()
  if (!isRestoring && isAuthenticated) {
    return <Navigate to="/dashboard" replace />
  }
  return (
    <main className="min-h-screen bg-slate-950 text-slate-100">
      <section className="mx-auto flex min-h-screen max-w-5xl items-center px-6">
        <div className="max-w-2xl">
          <p className="mb-4 text-sm font-semibold uppercase tracking-[0.24em] text-cyan-400">FOUNDLY</p>
          <h1 className="text-5xl font-bold tracking-tight sm:text-6xl">Return belongings. Restore trust.</h1>
          <p className="mt-6 max-w-xl text-lg leading-8 text-slate-300">
            A safer lost-and-found network for campus events and controlled venues.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/signin" className="rounded-lg bg-cyan-400 px-5 py-3 font-semibold text-slate-950">Sign in</Link>
            <Link to="/signup" className="rounded-lg border border-slate-700 px-5 py-3 font-semibold">Create account</Link>
            <Link to="/organizations/apply" className="rounded-lg border border-cyan-700 bg-cyan-950/40 px-5 py-3 font-semibold text-cyan-200">Register your organization</Link>
            <Link to="/organizations" className="rounded-lg border border-slate-700 px-5 py-3 font-semibold">Browse organizations</Link>
          </div>
          <ApiStatus />
        </div>
      </section>
    </main>
  )
}

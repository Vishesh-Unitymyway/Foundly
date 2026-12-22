import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { verifyOrganizationEmail } from '../../services/api/organizationApplications'

export function VerifyOrganizationEmailPage() {
  const [search] = useSearchParams()
  const [state, setState] = useState({ loading: false, error: '', result: null })
  const applicationId = search.get('application_id')
  const token = search.get('token')

  const verify = async () => {
    if (!applicationId || !token) {
      setState({ loading: false, error: 'This verification link is incomplete.', result: null })
      return
    }
    setState({ loading: true, error: '', result: null })
    try {
      const result = await verifyOrganizationEmail(applicationId, token)
      setState({ loading: false, error: '', result })
    } catch (error) {
      setState({ loading: false, error: error.message, result: null })
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-5 text-slate-100">
      <section className="w-full max-w-xl rounded-2xl border border-slate-800 bg-slate-900 p-8">
        <Link to="/" className="text-sm text-cyan-300">FOUNDLY</Link>
        {state.loading ? (
          <p role="status" className="mt-6 text-slate-300">Verifying your organization email…</p>
        ) : state.error ? (
          <>
            <h1 className="mt-6 text-2xl font-bold">Verification link unavailable</h1>
            <p role="alert" className="mt-3 text-amber-200">{state.error}</p>
          </>
        ) : (
          <>
            {state.result ? (
              <>
                <h1 className="mt-6 text-2xl font-bold">Email verified</h1>
                <p className="mt-3 text-slate-300">
                  Your official email is verified. The application is waiting for an explicit
                  Platform Admin review and is not approved automatically. It will not appear in
                  the organization selector until an admin approves it.
                </p>
                {state.result.admin_notification_sent ? (
                  <p className="mt-4 text-emerald-300">The review team has been notified.</p>
                ) : (
                  <p role="alert" className="mt-4 text-amber-200">
                    Email verification succeeded, but the review team notification could not be sent.
                    The application remains available in the protected Platform Admin review queue;
                    an administrator can still review it there.
                  </p>
                )}
              </>
            ) : (
              <>
                <h1 className="mt-6 text-2xl font-bold">Verify official email</h1>
                <p className="mt-3 text-slate-300">
                  This single-use link expires after one hour. Select below to verify the address
                  and send the application for Platform Admin review.
                </p>
                <button
                  type="button"
                  onClick={verify}
                  disabled={state.loading}
                  className="mt-5 rounded-lg bg-cyan-400 px-5 py-3 font-semibold text-slate-950"
                >
                  Verify official email
                </button>
              </>
            )}
          </>
        )}
        <Link to="/organizations" className="mt-6 inline-block text-cyan-300 underline">
          Return to organizations
        </Link>
      </section>
    </main>
  )
}

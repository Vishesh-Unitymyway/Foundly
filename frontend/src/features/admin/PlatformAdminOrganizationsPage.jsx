import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  approveOrganizationApplication,
  getOrganizationApplicationForReview,
  listOrganizationApplications,
  previewOrganizationDocument,
  rejectOrganizationApplication,
} from '../../services/api/organizationApplications'

export function PlatformAdminOrganizationsPage() {
  const [cursor, setCursor] = useState(null)
  const [previousCursors, setPreviousCursors] = useState([])
  const { data, isLoading, error } = useQuery({
    queryKey: ['platform-admin', 'organization-applications', cursor],
    queryFn: () => listOrganizationApplications(cursor),
  })

  if (isLoading) return <p role="status" className="text-slate-300">Loading applications…</p>
  if (error) return <p role="alert" className="text-red-300">{error.message}</p>

  return (
    <section>
      <h1 className="text-3xl font-bold">Organization applications</h1>
      <p className="mt-2 text-slate-400">
        Review official-email-verified applications and documents before approval.
      </p>
      {data.applications.length === 0 ? (
        <p className="mt-6 rounded-xl border border-slate-800 p-6 text-slate-400">
          No applications are waiting for review.
        </p>
      ) : (
        <div className="mt-6 grid gap-3">
          {data.applications.map((application) => (
            <Link
              key={application.application_id}
              to={`/platform-admin/organizations/${encodeURIComponent(application.application_id)}`}
              className="rounded-xl border border-slate-800 bg-slate-900/50 p-5 hover:border-cyan-700"
            >
              <span className="font-semibold">{application.organization_name}</span>
              <span className="ml-3 text-xs text-cyan-200">{application.status}</span>
              <p className="mt-2 text-sm text-slate-400">
                {application.official_email} · {application.city}, {application.state}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Submitted {new Date(application.created_at).toLocaleString()}
              </p>
            </Link>
          ))}
        </div>
      )}
      <div className="mt-5 flex gap-3">
        {previousCursors.length > 0 && (
          <button
            type="button"
            onClick={() => {
              setCursor(previousCursors.at(-1))
              setPreviousCursors((current) => current.slice(0, -1))
            }}
            className="rounded-lg border border-slate-700 px-4 py-2 text-sm"
          >
            Previous applications
          </button>
        )}
        {data.next_token && (
          <button
            type="button"
            onClick={() => {
              setPreviousCursors((current) => [...current, cursor])
              setCursor(data.next_token)
            }}
            className="rounded-lg border border-slate-700 px-4 py-2 text-sm"
          >
            Next applications
          </button>
        )}
      </div>
    </section>
  )
}

export function PlatformAdminOrganizationReviewPage() {
  const { applicationId } = useParams()
  const queryClient = useQueryClient()
  const [reason, setReason] = useState('')
  const [documentUrls, setDocumentUrls] = useState({})
  const [feedback, setFeedback] = useState('')
  const [errorMessage, setErrorMessage] = useState('')
  const { data, isLoading, error } = useQuery({
    queryKey: ['platform-admin', 'organization-application', applicationId],
    queryFn: () => getOrganizationApplicationForReview(applicationId),
  })
  const preview = useMutation({
    mutationFn: ({ applicationId: id, documentId }) => previewOrganizationDocument(id, documentId),
    onSuccess: (result, variables) => {
      setDocumentUrls((current) => ({ ...current, [variables.documentId]: result }))
    },
  })
  const approve = useMutation({
    mutationFn: approveOrganizationApplication,
    onSuccess: (result) => {
      setFeedback(result.representative_notification_sent
        ? 'Organization approved. The representative was notified.'
        : 'Organization approved. Representative email delivery failed; check SES configuration.')
      queryClient.invalidateQueries({ queryKey: ['platform-admin', 'organization-applications'] })
      queryClient.invalidateQueries({ queryKey: ['platform-admin', 'organization-application', applicationId] })
    },
  })
  const reject = useMutation({
    mutationFn: ({ applicationId: id, reason: rejectionReason }) =>
      rejectOrganizationApplication(id, rejectionReason),
    onSuccess: (result) => {
      setFeedback(result.representative_notification_sent
        ? 'Application rejected. The representative was notified.'
        : 'Application rejected. Representative email delivery failed; check SES configuration.')
      queryClient.invalidateQueries({ queryKey: ['platform-admin', 'organization-applications'] })
      queryClient.invalidateQueries({ queryKey: ['platform-admin', 'organization-application', applicationId] })
    },
  })

  if (isLoading) return <p role="status" className="text-slate-300">Loading application…</p>
  if (error) return <p role="alert" className="text-red-300">{error.message}</p>

  const submitRejection = () => {
    if (reason.trim().length < 10) {
      setErrorMessage('Provide a clear rejection explanation of at least 10 characters.')
      return
    }
    setErrorMessage('')
    reject.mutate({ applicationId, reason: reason.trim() })
  }

  return (
    <section className="max-w-4xl">
      <Link to="/platform-admin/organizations" className="text-sm text-cyan-300 underline">
        Back to applications
      </Link>
      <div className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold">{data.organization_name}</h1>
          <p className="mt-2 text-sm text-cyan-200">{data.status}</p>
        </div>
        <p className="text-sm text-slate-400">
          Application {data.application_id}<br />
          Submitted {new Date(data.created_at).toLocaleString()}
        </p>
      </div>
      <dl className="mt-6 grid gap-4 rounded-xl border border-slate-800 bg-slate-900/50 p-5 sm:grid-cols-2">
        <Detail label="Organization type" value={data.organization_type} />
        <Detail label="Official email" value={data.official_email} />
        <Detail label="Representative" value={data.representative_name} />
        <Detail label="Designation" value={data.designation} />
        <Detail label="Contact phone" value={data.contact_phone} />
        <Detail label="Address" value={`${data.address}, ${data.city}, ${data.state}`} />
        <Detail label="Website" value={data.website || 'Not provided'} />
        <Detail label="Email verified" value={data.email_verified_at
          ? `${data.verified_email} · ${new Date(data.email_verified_at).toLocaleString()}`
          : 'Not verified'} />
        <div className="sm:col-span-2">
          <dt className="text-xs uppercase tracking-wide text-slate-500">Description</dt>
          <dd className="mt-1 text-sm text-slate-200">{data.description}</dd>
        </div>
      </dl>

      <section className="mt-6">
        <h2 className="text-xl font-semibold">Supporting documents</h2>
        <ul className="mt-3 grid gap-3">
          {data.documents.map((document) => {
            const signed = documentUrls[document.document_id]
            return (
              <li key={document.document_id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 p-4">
                <div>
                  <p className="font-medium">{document.filename}</p>
                  <p className="text-xs text-slate-400">
                    {document.content_type} · {(document.size_bytes / 1024 / 1024).toFixed(1)} MB
                  </p>
                </div>
                {signed ? (
                  <a href={signed.url} target="_blank" rel="noreferrer" className="text-sm text-cyan-300 underline">
                    Open secure preview (expires {new Date(signed.expires_at).toLocaleTimeString()})
                  </a>
                ) : (
                  <button
                    type="button"
                    disabled={preview.isPending}
                    onClick={() => preview.mutate({ applicationId, documentId: document.document_id })}
                    className="rounded-lg border border-slate-700 px-3 py-2 text-sm disabled:opacity-50"
                  >
                    Create secure preview
                  </button>
                )}
              </li>
            )
          })}
        </ul>
        {preview.error && <p role="alert" className="mt-2 text-sm text-red-300">{preview.error.message}</p>}
      </section>

      {data.status === 'PENDING_VERIFICATION' && (
        <section className="mt-8 rounded-xl border border-slate-800 bg-slate-900/50 p-5">
          <h2 className="text-xl font-semibold">Review decision</h2>
          <p className="mt-2 text-sm text-slate-400">
            Approval creates the organization and grants its verified representative the
            ORGANIZATION_ADMIN role. These decisions are audited and cannot be repeated.
          </p>
          {errorMessage && <p role="alert" className="mt-3 text-sm text-amber-200">{errorMessage}</p>}
          {(approve.error || reject.error) && (
            <p role="alert" className="mt-3 text-sm text-red-300">
              {(approve.error || reject.error).message}
            </p>
          )}
          <div className="mt-5 grid gap-3">
            <button
              type="button"
              disabled={approve.isPending || reject.isPending}
              onClick={() => approve.mutate(applicationId)}
              className="rounded-lg bg-emerald-400 px-4 py-3 font-semibold text-slate-950 disabled:opacity-50"
            >
              Approve organization
            </button>
            <label className="text-sm font-medium">
              Rejection explanation (required)
              <textarea value={reason} onChange={(event) => setReason(event.target.value)} minLength={10} maxLength={1000} rows={3} className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-3" />
            </label>
            <button
              type="button"
              disabled={approve.isPending || reject.isPending}
              onClick={submitRejection}
              className="rounded-lg border border-red-800 px-4 py-3 font-semibold text-red-200 disabled:opacity-50"
            >
              Reject application
            </button>
          </div>
        </section>
      )}
      {feedback && <p role="status" className="mt-4 text-sm text-emerald-300">{feedback}</p>}
    </section>
  )
}

function Detail({ label, value }) {
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-1 text-sm text-slate-200">{value}</dd>
    </div>
  )
}

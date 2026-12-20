import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { EmptyState } from '../../components/feedback/EmptyState'
import { ErrorState } from '../../components/feedback/ErrorState'
import { LoadingState } from '../../components/feedback/LoadingState'
import {
  completeHandover,
  confirmCustody,
  createHandover,
  listAdminClaims,
  listOrganizationReports,
  listOrganizationMatches,
  previewClaimEvidence,
  reviewClaim,
} from '../../services/api/admin'
import { Link } from 'react-router-dom'
import { useState } from 'react'
import { useAuth } from '../auth/useAuth'

export function AdminPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [handoverCode, setHandoverCode] = useState('')
  const [activeFoundReportId, setActiveFoundReportId] = useState('')
  const [handoverSession, setHandoverSession] = useState(null)
  const [feedback, setFeedback] = useState('')
  const [reviewNotes, setReviewNotes] = useState({})
  const [evidenceLinks, setEvidenceLinks] = useState({})
  const { data, isLoading, error } = useQuery({
    queryKey: ['admin', 'claims', user?.userId],
    queryFn: listAdminClaims,
  })
  const organizationReports = useQuery({
    queryKey: ['organization', 'reports', user?.userId],
    queryFn: listOrganizationReports,
  })
  const organizationMatches = useQuery({
    queryKey: ['organization', 'matches', user?.userId],
    queryFn: listOrganizationMatches,
  })
  const review = useMutation({
    mutationFn: ({ claimId, decision, notes }) => reviewClaim(claimId, decision, notes),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin', 'claims'] }),
  })
  const evidencePreview = useMutation({
    mutationFn: ({ claimId, objectKey }) => previewClaimEvidence(claimId, objectKey),
    onSuccess: (response, variables) => setEvidenceLinks((current) => ({
      ...current,
      [variables.objectKey]: response.url,
    })),
  })
  const custody = useMutation({
    mutationFn: confirmCustody,
    onSuccess: () => setFeedback('Physical custody confirmed.'),
  })
  const startHandover = useMutation({
    mutationFn: createHandover,
    onSuccess: (session) => {
      setHandoverSession(session)
      setFeedback(
        session.one_time_code
          ? `Handover started. One-time code: ${session.one_time_code}`
          : 'Handover session started.',
      )
    },
  })
  const finishHandover = useMutation({
    mutationFn: ({ sessionId, code }) => completeHandover(sessionId, code),
    onSuccess: () => {
      setFeedback('Handover completed and the item marked returned.')
      setHandoverSession(null)
      setHandoverCode('')
      queryClient.invalidateQueries({ queryKey: ['admin', 'claims'] })
    },
  })

  if (isLoading || organizationReports.isLoading || organizationMatches.isLoading) {
    return <LoadingState label="Loading organization dashboard..." />
  }
  if (error || organizationReports.error || organizationMatches.error) {
    return <ErrorState message={(error || organizationReports.error || organizationMatches.error).message} />
  }
  const claims = data || []
  const reports = organizationReports.data || []
  const lostReports = reports.filter((report) => report.report_type === 'LOST')
  const foundReports = reports.filter((report) => report.report_type === 'FOUND')
  const potentialMatches = organizationMatches.data || []
  const pendingClaims = claims.filter((claim) =>
    ['SUBMITTED', 'UNDER_REVIEW', 'NEEDS_INFORMATION', 'DISPUTED'].includes(claim.claim_status),
  )
  const returnedItems = foundReports.filter((report) => report.status === 'RETURNED')

  return (
    <div>
      <h1 className="text-3xl font-bold">Organization dashboard</h1>
      {feedback && <p role="status" className="mt-3 text-sm text-cyan-200">{feedback}</p>}
      {[review, evidencePreview, custody, startHandover, finishHandover]
        .filter((mutation) => mutation.error)
        .map((mutation, index) => (
          <div className="mt-3" key={index}>
            <ErrorState message={mutation.error.message} />
          </div>
        ))}
      <section className="mt-6">
        <h2 className="text-xl font-semibold">Submitted lost and found reports</h2>
        <p className="mt-1 text-sm text-slate-400">
          Reports are limited to organizations assigned to your account. Private ownership details are shown only during claim review.
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-3">
          <DashboardStat label="All reports" value={reports.length} />
          <DashboardStat label="Lost reports" value={lostReports.length} />
          <DashboardStat label="Found reports" value={foundReports.length} />
          <DashboardStat label="Potential matches" value={potentialMatches.length} />
          <DashboardStat label="Pending claims" value={pendingClaims.length} />
          <DashboardStat label="Returned items" value={returnedItems.length} />
        </div>
        {reports.length === 0 ? (
          <div className="mt-4">
            <EmptyState
              title="No reports yet"
              description="Lost and found reports submitted to your organization will appear here."
            />
          </div>
        ) : (
          <div className="mt-4 grid gap-3">
            {reports.map((report) => (
              <article
                key={report.report_id}
                className="rounded-xl border border-slate-800 bg-slate-900/40 p-5"
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-semibold">
                      {report.report_type} · {report.category}
                    </p>
                    <p className="mt-1 text-xs text-slate-500">
                      Organization {report.venue_id} · {report.status}
                    </p>
                  </div>
                  <Link
                    to={`/reports/${encodeURIComponent(report.report_id)}`}
                    className="text-sm text-cyan-300 underline"
                  >
                    View report
                  </Link>
                </div>
                <p className="mt-3 text-sm text-slate-300">{report.public_description}</p>
                <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
                  <ReportDetail label="Colour" value={report.approximate_colour} />
                  <ReportDetail label="Brand" value={report.brand} />
                  <ReportDetail label="Location" value={report.location_zone} />
                  <ReportDetail
                    label="Approximate time"
                    value={Object.values(report.reported_time_range || {}).join(', ')}
                  />
                  <ReportDetail
                    label="Distinctive features"
                    value={(report.distinctive_features || []).join(', ')}
                  />
                  <ReportDetail
                    label="Photographs"
                    value={report.image_object_keys?.length ? `${report.image_object_keys.length} uploaded` : 'None'}
                  />
                </dl>
              </article>
            ))}
          </div>
        )}
      </section>
      <section className="mt-8">
        <h2 className="text-xl font-semibold">Potential matches</h2>
        <p className="mt-1 text-sm text-slate-400">
          Suggestions are not proof of ownership. Review conflicting details and let people submit private claims.
        </p>
        {potentialMatches.length === 0 ? (
          <p className="mt-4 text-sm text-slate-400">No active candidate matches for your organization yet.</p>
        ) : (
          <div className="mt-4 grid gap-3">
            {potentialMatches.map((match) => (
              <article key={match.match_id} className="rounded-xl border border-slate-800 p-4">
                <p className="font-semibold text-cyan-200">{match.label} · {match.counterpart_report?.item_name}</p>
                <p className="mt-1 text-sm text-slate-300">{match.explanation}</p>
                <p className="mt-1 text-sm text-slate-400">{match.suggested_next_action}</p>
              </article>
            ))}
          </div>
        )}
      </section>
      {feedback && (
        <div className="mt-5 rounded-lg border border-cyan-800 bg-cyan-950/30 p-4 text-sm text-cyan-200">
          {feedback}
        </div>
      )}

      <section className="mt-6 rounded-xl border border-slate-800 p-5">
        <h2 className="text-lg font-semibold">Found item custody and handover</h2>
        <p className="mt-2 text-sm text-slate-400">
          Confirm the item is physically held by authorized venue staff. After a claim is approved, agree on a supervised pickup through your institution&apos;s approved contact channel.
        </p>
        <label htmlFor="found-report-id" className="mt-4 block text-sm font-medium">
          Found report ID
        </label>
        <input
          id="found-report-id"
          value={activeFoundReportId}
          onChange={(event) => setActiveFoundReportId(event.target.value)}
          className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
          placeholder="Paste the found report ID"
        />
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={!activeFoundReportId || custody.isPending}
            onClick={() => custody.mutate(activeFoundReportId)}
            className="rounded-lg border border-slate-700 px-4 py-2 disabled:opacity-50"
          >
            {custody.isPending ? 'Confirming...' : 'Confirm custody'}
          </button>
          <button
            type="button"
            disabled={!activeFoundReportId || startHandover.isPending}
            onClick={() => startHandover.mutate(activeFoundReportId)}
            className="rounded-lg bg-cyan-400 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
          >
            {startHandover.isPending ? 'Starting...' : 'Start handover'}
          </button>
        </div>
        {(custody.error || startHandover.error || finishHandover.error) && (
          <div className="mt-4">
            <ErrorState message={(custody.error || startHandover.error || finishHandover.error).message} />
          </div>
        )}

        {handoverSession && (
          <div className="mt-5 rounded-lg border border-cyan-900 bg-cyan-950/20 p-4">
            <p className="text-sm text-slate-300">
              Session: {handoverSession.session_id}
            </p>
            <label htmlFor="handover-code" className="mt-4 block text-sm font-medium">
              Staff verification code
            </label>
            <input
              id="handover-code"
              inputMode="numeric"
              maxLength={6}
              value={handoverCode}
              onChange={(event) => setHandoverCode(event.target.value.replace(/\D/g, '').slice(0, 6))}
              className="mt-2 rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
              placeholder="6-digit code"
            />
            <button
              type="button"
              disabled={handoverCode.length !== 6 || finishHandover.isPending}
              onClick={() => finishHandover.mutate({
                sessionId: handoverSession.session_id,
                code: handoverCode,
              })}
              className="ml-3 rounded-lg bg-cyan-400 px-4 py-3 font-semibold text-slate-950 disabled:opacity-50"
            >
              Complete handover
            </button>
          </div>
        )}
      </section>

      {claims.length === 0 ? (
        <div className="mt-6">
          <EmptyState title="No claims to review" description="New ownership claims will appear here." />
        </div>
      ) : (
        <div className="mt-6 grid gap-4">
          {claims.map((claim) => (
            <article key={claim.claim_id} className="rounded-xl border border-slate-800 p-5">
              <div className="flex flex-wrap justify-between gap-3">
                <div>
                  <p className="font-semibold">Claim {claim.claim_id.slice(0, 8)}</p>
                  <p className="mt-1 text-sm text-slate-400">Status: {claim.claim_status}</p>
                  <p className="mt-1 text-xs text-slate-500">Found report: {claim.found_report_id}</p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => setActiveFoundReportId(claim.found_report_id)}
                    className="rounded-lg border border-slate-700 px-3 py-2"
                  >
                    Use report for custody
                  </button>
                  {claim.claim_status === 'SUBMITTED' && (
                    <button
                      type="button"
                      onClick={() => review.mutate({ claimId: claim.claim_id, decision: 'UNDER_REVIEW' })}
                      className="rounded-lg border border-slate-700 px-3 py-2"
                    >
                      Review
                    </button>
                  )}
                  {claim.claim_status === 'UNDER_REVIEW' && (
                    <>
                      <button
                        type="button"
                        disabled={!reviewNotes[claim.claim_id]?.trim()}
                        onClick={() => review.mutate({
                          claimId: claim.claim_id,
                          decision: 'NEEDS_INFORMATION',
                          notes: reviewNotes[claim.claim_id].trim(),
                        })}
                        className="rounded-lg border border-amber-800 px-3 py-2 text-amber-200"
                      >
                        Request more information
                      </button>
                      <button
                        type="button"
                        onClick={() => review.mutate({
                          claimId: claim.claim_id,
                          decision: 'APPROVED',
                          notes: reviewNotes[claim.claim_id] || '',
                        })}
                        className="rounded-lg bg-cyan-400 px-3 py-2 font-semibold text-slate-950"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        disabled={!reviewNotes[claim.claim_id]?.trim()}
                        onClick={() => review.mutate({
                          claimId: claim.claim_id,
                          decision: 'REJECTED',
                          notes: reviewNotes[claim.claim_id].trim(),
                        })}
                        className="rounded-lg border border-red-800 px-3 py-2 text-red-300"
                      >
                        Reject
                      </button>
                    </>
                  )}
                </div>
              </div>
              {['SUBMITTED', 'UNDER_REVIEW'].includes(claim.claim_status) && (
                <div className="mt-4">
                  <label htmlFor={`review-notes-${claim.claim_id}`} className="text-sm font-medium">
                    Reviewer notes {claim.claim_status === 'UNDER_REVIEW' && '(required to request information or reject)'}
                  </label>
                  <textarea
                    id={`review-notes-${claim.claim_id}`}
                    value={reviewNotes[claim.claim_id] || ''}
                    onChange={(event) => setReviewNotes((current) => ({
                      ...current,
                      [claim.claim_id]: event.target.value,
                    }))}
                    className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
                    placeholder="Explain what is missing or why the claim does not establish ownership."
                  />
                </div>
              )}
              {Object.entries(claim.responses_to_private_questions || {}).map(([question, answer]) => (
                <div key={question} className="mt-4 rounded-lg bg-slate-950 p-4">
                  <p className="text-xs uppercase tracking-wide text-slate-500">Private claimant detail</p>
                  <p className="mt-1 text-sm font-medium">{question}</p>
                  <p className="mt-1 text-sm text-slate-300">{answer}</p>
                </div>
              ))}
              {!!claim.supporting_evidence_keys?.length && (
                <div className="mt-4">
                  <p className="text-sm font-medium">Private supporting evidence</p>
                  {claim.supporting_evidence_keys.map((objectKey) => (
                    <div key={objectKey} className="mt-2 flex flex-wrap items-center gap-3 text-xs">
                      <span className="break-all text-slate-400">{objectKey.split('/').at(-1)}</span>
                      <button
                        type="button"
                        disabled={evidencePreview.isPending}
                        onClick={() => evidencePreview.mutate({ claimId: claim.claim_id, objectKey })}
                        className="rounded border border-slate-700 px-3 py-1 text-cyan-200"
                      >
                        Create secure preview link
                      </button>
                      {evidenceLinks[objectKey] && (
                        <a
                          href={evidenceLinks[objectKey]}
                          target="_blank"
                          rel="noreferrer"
                          className="text-cyan-300 underline"
                        >
                          Open private evidence
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              )}
              {(review.error || evidencePreview.error) && (
                <div className="mt-4">
                  <ErrorState message={(review.error || evidencePreview.error).message} />
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  )
}

function DashboardStat({ label, value }) {
  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-4">
      <p className="text-sm text-slate-400">{label}</p>
      <p className="mt-1 text-2xl font-semibold">{value}</p>
    </div>
  )
}

function ReportDetail({ label, value }) {
  if (!value) return null
  return (
    <div>
      <dt className="text-xs uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-1 text-slate-300">{value}</dd>
    </div>
  )
}

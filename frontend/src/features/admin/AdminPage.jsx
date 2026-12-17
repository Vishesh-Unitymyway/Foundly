import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { EmptyState } from '../../components/feedback/EmptyState'
import { ErrorState } from '../../components/feedback/ErrorState'
import { LoadingState } from '../../components/feedback/LoadingState'
import {
  completeHandover,
  confirmCustody,
  createHandover,
  listAdminClaims,
  reviewClaim,
} from '../../services/api/admin'
import { useState } from 'react'
import { useAuth } from '../auth/useAuth'

export function AdminPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [handoverCode, setHandoverCode] = useState('')
  const [activeFoundReportId, setActiveFoundReportId] = useState('')
  const [handoverSession, setHandoverSession] = useState(null)
  const [feedback, setFeedback] = useState('')
  const { data, isLoading, error } = useQuery({
    queryKey: ['admin', 'claims', user?.userId],
    queryFn: listAdminClaims,
  })
  const review = useMutation({
    mutationFn: ({ claimId, decision }) => reviewClaim(claimId, decision),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin', 'claims'] }),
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

  if (isLoading) return <LoadingState label="Loading claims..." />
  if (error) return <ErrorState message={error.message} />
  const claims = data || []

  return (
    <div>
      <h1 className="text-3xl font-bold">Claim review</h1>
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
                        onClick={() => review.mutate({ claimId: claim.claim_id, decision: 'APPROVED' })}
                        className="rounded-lg bg-cyan-400 px-3 py-2 font-semibold text-slate-950"
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => review.mutate({ claimId: claim.claim_id, decision: 'REJECTED' })}
                        className="rounded-lg border border-red-800 px-3 py-2 text-red-300"
                      >
                        Reject
                      </button>
                    </>
                  )}
                </div>
              </div>
              {Object.entries(claim.responses_to_private_questions || {}).map(([question, answer]) => (
                <div key={question} className="mt-4 rounded-lg bg-slate-950 p-4">
                  <p className="text-xs uppercase tracking-wide text-slate-500">Private claimant detail</p>
                  <p className="mt-1 text-sm font-medium">{question}</p>
                  <p className="mt-1 text-sm text-slate-300">{answer}</p>
                </div>
              ))}
              {review.error && <div className="mt-4"><ErrorState message={review.error.message} /></div>}
            </article>
          ))}
        </div>
      )}
    </div>
  )
}

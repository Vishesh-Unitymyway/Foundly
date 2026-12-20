import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { EmptyState } from '../../components/feedback/EmptyState'
import { ErrorState } from '../../components/feedback/ErrorState'
import { LoadingState } from '../../components/feedback/LoadingState'
import { listMyClaims } from '../../services/api/claims'
import { updateClaim } from '../../services/api/claims'
import { useState } from 'react'

export function ClaimsPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [updates, setUpdates] = useState({})
  const resubmit = useMutation({
    mutationFn: ({ claimId, payload }) => updateClaim(claimId, payload),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['claims', 'mine', user?.userId] }),
  })
  const { data, isLoading, error } = useQuery({
    queryKey: ['claims', 'mine', user?.userId],
    queryFn: listMyClaims,
  })

  if (isLoading) return <LoadingState label="Loading claims..." />
  if (error) return <ErrorState message={error.message} />
  if (!data?.length) {
    return <EmptyState title="No ownership claims" description="Claims you submit will appear here." />
  }

  return (
    <div>
      <h1 className="text-3xl font-bold">My claims</h1>
      <p className="mt-2 text-sm text-slate-400">
        Venue staff review your private details and confirm the item is in custody before arranging a supervised pickup.
      </p>
      {resubmit.error && (
        <div className="mt-4">
          <ErrorState title="Unable to send claim information" message={resubmit.error.message} />
        </div>
      )}
      <div className="mt-6 grid gap-4">
        {data.map((claim) => (
          <article key={claim.claim_id} className="rounded-xl border border-slate-800 p-5">
            <div className="flex justify-between gap-4">
              <span className="text-sm text-slate-400">Claim {claim.claim_id.slice(0, 8)}</span>
              <span className="rounded-full border border-slate-700 px-3 py-1 text-xs">{claim.claim_status}</span>
            </div>
            <Link
              to={`/reports/${claim.found_report_id}`}
              className="mt-3 inline-block text-sm text-cyan-300 underline"
            >
              View found item
            </Link>
            {claim.reviewer_notes && <p className="mt-3 text-sm text-slate-300">{claim.reviewer_notes}</p>}
            {claim.claim_status === 'NEEDS_INFORMATION' && (
              <div className="mt-4 grid gap-3">
                <label htmlFor={`claim-update-${claim.claim_id}`} className="text-sm font-medium">
                  Add the requested ownership information
                </label>
                <textarea
                  id={`claim-update-${claim.claim_id}`}
                  value={updates[claim.claim_id] || ''}
                  onChange={(event) => setUpdates((current) => ({
                    ...current,
                    [claim.claim_id]: event.target.value,
                  }))}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-4 py-3"
                  placeholder="Add a detail only the item owner would know."
                />
                <button
                  type="button"
                  disabled={!updates[claim.claim_id]?.trim() || resubmit.isPending}
                  onClick={() => resubmit.mutate({
                    claimId: claim.claim_id,
                    payload: {
                      answers: {
                        ...claim.responses_to_private_questions,
                        additional_information: updates[claim.claim_id].trim(),
                      },
                      supporting_evidence_keys: claim.supporting_evidence_keys,
                    },
                  })}
                  className="w-fit rounded-lg bg-cyan-400 px-4 py-2 font-semibold text-slate-950 disabled:opacity-50"
                >
                  {resubmit.isPending ? 'Sending...' : 'Send information for review'}
                </button>
              </div>
            )}
          </article>
        ))}
      </div>
    </div>
  )
}

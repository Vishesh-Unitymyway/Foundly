import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { EmptyState } from '../../components/feedback/EmptyState'
import { ErrorState } from '../../components/feedback/ErrorState'
import { LoadingState } from '../../components/feedback/LoadingState'
import { listMyClaims } from '../../services/api/claims'

export function ClaimsPage() {
  const { user } = useAuth()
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
          </article>
        ))}
      </div>
    </div>
  )
}

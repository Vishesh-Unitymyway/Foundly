import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { LoadingState } from '../../components/feedback/LoadingState'
import { ErrorState } from '../../components/feedback/ErrorState'
import { useAuth } from '../auth/useAuth'
import { cancelReport, getReport } from '../../services/api/reports'
import { listReportMatches } from '../../services/api/matches'

export function ReportDetailPage() {
  const { reportId } = useParams()
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const { data: report, isLoading, error } = useQuery({
    queryKey: ['reports', reportId, user?.userId],
    queryFn: () => getReport(reportId),
  })
  const cancellation = useMutation({
    mutationFn: () => cancelReport(reportId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['reports'] })
    },
  })
  const matches = useQuery({
    queryKey: ['reports', reportId, user?.userId, 'matches'],
    queryFn: () => listReportMatches(reportId),
  })

  if (isLoading) return <LoadingState label="Loading report..." />
  if (error) return <ErrorState message={error.message} />
  if (!report) return null

  const canCancel = report.status === 'ACTIVE' || report.status === 'REPORTED'

  return (
    <div className="max-w-3xl">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-widest text-cyan-400">{report.report_type}</p>
          <h1 className="mt-2 text-3xl font-bold">{report.item_name}</h1>
        </div>
        <span className="rounded-full border border-slate-700 px-3 py-1 text-sm text-slate-300">{report.status}</span>
      </div>
      <dl className="mt-8 grid gap-4 rounded-xl border border-slate-800 p-5 sm:grid-cols-2">
        <Detail label="Description" value={report.public_description} wide />
        <Detail label="Organization" value={report.organization_id} />
        <Detail label="Date" value={report.item_date} />
        <Detail label="Colour" value={report.approximate_colour} />
        <Detail label="Brand" value={report.brand} />
        <Detail label="Location" value={report.location_zone} />
      </dl>
      {canCancel && (
        <button
          type="button"
          onClick={() => cancellation.mutate()}
          disabled={cancellation.isPending}
          className="mt-6 rounded-lg border border-red-800 px-4 py-2 text-red-300 disabled:opacity-60"
        >
          {cancellation.isPending ? 'Cancelling...' : 'Cancel report'}
        </button>
      )}
      {report.report_type === 'LOST' && (
        <p className="mt-5 text-sm text-slate-400">
          If a found item looks like yours, submit a claim from its match card. Venue staff will verify it and coordinate a supervised pickup.
        </p>
      )}
      <section className="mt-10">
        <h2 className="text-xl font-bold">Potential matches</h2>
        <p className="mt-2 text-sm text-slate-400">
        Matches are suggestions, not proof of ownership. Scores are ranking signals, not probabilities. Keep unique identifying details private and share them only with authorized staff.
        </p>
        {matches.isLoading && <p className="mt-4 text-sm text-slate-400">Finding candidates...</p>}
        {matches.error && <div className="mt-4"><ErrorState message={matches.error.message} /></div>}
        {matches.data && matches.data.length === 0 && (
          <p className="mt-4 text-sm text-slate-400">No potential matches found yet. We will check again when a relevant item is reported.</p>
        )}
        {matches.data && matches.data.length > 0 && (
          <div className="mt-4 grid gap-4">
            {matches.data.map((match) => (
              <article key={match.match_id} className="rounded-xl border border-slate-800 p-5">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <p className="font-semibold text-cyan-300">{match.label}</p>
                    <p className="mt-1 text-sm text-slate-300">{match.explanation}</p>
                    <p className="mt-2 text-sm text-slate-300">{match.suggested_next_action}</p>
                  </div>
                  <span className="text-sm text-slate-400">Match score {Math.round(match.score * 100)}/100</span>
                </div>
                {match.counterpart_report && (
                  <div className="mt-4 border-t border-slate-800 pt-4">
                    <p className="font-medium">
                      {match.counterpart_report.report_type === 'FOUND'
                        ? 'Found item'
                        : 'Related lost item'}
                      : {match.counterpart_report.category}
                    </p>
                    <p className="mt-2 text-sm text-slate-300">
                      {match.counterpart_report.public_description}
                    </p>
                    <p className="mt-2 text-xs text-slate-400">
                      {match.counterpart_report.approximate_colour || 'Colour not listed'}
                      {match.counterpart_report.location_zone
                        ? ` · ${match.counterpart_report.location_zone}`
                        : ''}
                    </p>
                    <Link
                      to={`/reports/${match.counterpart_report.report_id}`}
                      className="mt-4 inline-flex rounded-lg border border-slate-600 px-4 py-2 text-sm font-medium text-cyan-200 hover:border-cyan-400"
                    >
                      {match.counterpart_report.report_type === 'FOUND'
                        ? 'View found item'
                        : 'View related lost report'}
                    </Link>
                    {report.report_type === 'LOST'
                      && match.counterpart_report.report_type === 'FOUND' && (
                      <Link
                        to={`/found-reports/${match.counterpart_report.report_id}/claim?lost_report_id=${encodeURIComponent(report.report_id)}`}
                        className="mt-4 inline-flex rounded-lg bg-cyan-400 px-4 py-2 text-sm font-semibold text-slate-950"
                      >
                        Submit ownership claim
                      </Link>
                    )}
                    {report.report_type === 'LOST'
                      && match.counterpart_report.report_type === 'FOUND' && (
                      <p className="mt-3 text-xs text-slate-400">
                        Finder contact details are kept private. Submit a claim and venue staff will verify it and coordinate a supervised pickup.
                      </p>
                    )}
                    {report.report_type === 'FOUND' && (
                      <p className="mt-3 text-xs text-slate-400">
                        Keep the item with authorized venue staff. The matched owner can submit a claim; staff will verify it before arranging pickup.
                      </p>
                    )}
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
      {cancellation.error && <div className="mt-4"><ErrorState message={cancellation.error.message} /></div>}
    </div>
  )
}

function Detail({ label, value, wide = false }) {
  return (
    <div className={wide ? 'sm:col-span-2' : ''}>
      <dt className="text-sm text-slate-500">{label}</dt>
      <dd className="mt-1 text-slate-200">{value || 'Not provided'}</dd>
    </div>
  )
}

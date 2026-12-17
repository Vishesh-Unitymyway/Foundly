import { useAuth } from '../auth/useAuth'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { listMyReports } from '../../services/api/reports'
import { listMyClaims } from '../../services/api/claims'
import { LoadingState } from '../../components/feedback/LoadingState'
import { ErrorState } from '../../components/feedback/ErrorState'

export function DashboardPage() {
  const { user } = useAuth()
  const reports = useQuery({
    queryKey: ['reports', 'mine', user?.userId],
    queryFn: () => listMyReports({ limit: 100, offset: 0 }),
  })
  const claims = useQuery({
    queryKey: ['claims', 'mine', user?.userId],
    queryFn: listMyClaims,
  })

  const reportItems = reports.data?.items || []
  const claimItems = claims.data || []
  const activeReports = reportItems.filter((report) =>
    ['ACTIVE', 'REPORTED', 'IN_CUSTODY', 'RESERVED'].includes(report.status),
  ).length
  const openClaims = claimItems.filter((claim) =>
    ['SUBMITTED', 'UNDER_REVIEW'].includes(claim.claim_status),
  ).length

  return (
    <div>
      <h1 className="text-3xl font-bold">Welcome, {user?.displayName}</h1>
      <p className="mt-2 text-slate-400">
        Report a lost or found item and track matching and claim activity.
      </p>

      {(reports.isLoading || claims.isLoading) && (
        <div className="mt-6"><LoadingState label="Loading your activity..." /></div>
      )}
      {(reports.error || claims.error) && (
        <div className="mt-6">
          <ErrorState message={reports.error?.message || claims.error?.message} />
        </div>
      )}

      <div className="mt-8 grid gap-4 sm:grid-cols-3">
        <StatCard label="Active reports" value={activeReports} />
        <StatCard label="Open claims" value={openClaims} />
        <StatCard label="Total reports" value={reportItems.length} />
      </div>

      <div className="mt-8 grid gap-4 sm:grid-cols-2">
        <Link to="/reports/lost/new" className="rounded-xl border border-slate-700 p-6 text-left hover:border-cyan-400">
          <span className="text-lg font-semibold">Report a lost item</span>
          <p className="mt-2 text-sm text-slate-400">
            Add visible details, location, time, and optional photos.
          </p>
        </Link>
        <Link to="/reports/found/new" className="rounded-xl border border-slate-700 p-6 text-left hover:border-cyan-400">
          <span className="text-lg font-semibold">Report a found item</span>
          <p className="mt-2 text-sm text-slate-400">
            Record the item safely while custodianship is verified.
          </p>
        </Link>
      </div>

      {reportItems.length > 0 && (
        <div className="mt-8 grid gap-8">
          <DashboardReportSection title="Lost item reports" type="LOST" reports={reportItems} />
          <DashboardReportSection title="Found item reports" type="FOUND" reports={reportItems} />
          <Link to="/reports" className="text-sm text-cyan-400">View all reports</Link>
        </div>
      )}
    </div>
  )
}

function StatCard({ label, value }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-5">
      <p className="text-sm text-slate-400">{label}</p>
      <p className="mt-2 text-3xl font-bold">{value}</p>
    </div>
  )
}

function DashboardReportSection({ title, type, reports }) {
  const items = reports.filter((report) => report.report_type === type).slice(0, 2)

  return (
    <section>
      <h2 className="text-xl font-bold">{title}</h2>
      {items.length === 0 ? (
        <p className="mt-3 text-sm text-slate-400">No {type.toLowerCase()} reports yet.</p>
      ) : (
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {items.map((report) => (
            <Link
              key={report.report_id}
              to={`/reports/${report.report_id}`}
              className="rounded-xl border border-slate-800 p-5 hover:border-cyan-400"
            >
              <div className="flex justify-between gap-3">
                <span className="font-semibold">{report.category}</span>
                <span className="text-xs text-slate-400">{report.status}</span>
              </div>
              <p className="mt-2 line-clamp-2 text-sm text-slate-300">
                {report.public_description}
              </p>
            </Link>
          ))}
        </div>
      )}
    </section>
  )
}

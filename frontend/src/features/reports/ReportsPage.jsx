import { useState } from 'react'
import { LoadingState } from '../../components/feedback/LoadingState'
import { ErrorState } from '../../components/feedback/ErrorState'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/useAuth'
import { listMyReports } from '../../services/api/reports'

export function ReportsPage() {
  const { user } = useAuth()
  const [offset, setOffset] = useState(0)
  const { data, isLoading, isFetching, error } = useQuery({
    queryKey: ['reports', 'mine', user?.userId, offset],
    queryFn: () => listMyReports({ limit: 20, offset }),
  })

  return (
    <div>
      <h1 className="text-3xl font-bold">My reports</h1>
      <div className="mt-8">
        {isLoading && <LoadingState />}
        {error && <ErrorState message={error.message} />}
        {data && (
          <div className="grid gap-8">
            <ReportSection
              title="Lost item reports"
              reportType="LOST"
              reports={data.items}
              emptyText="Your lost-item reports will appear here."
            />
            <ReportSection
              title="Found item reports"
              reportType="FOUND"
              reports={data.items}
              emptyText="Your found-item reports will appear here."
            />
            {(offset > 0 || data.has_more) && (
              <nav aria-label="Report history pages" className="flex items-center justify-between">
                <button
                  type="button"
                  disabled={offset === 0 || isFetching}
                  onClick={() => setOffset((current) => Math.max(0, current - 20))}
                  className="rounded-lg border border-slate-700 px-4 py-2 text-sm disabled:opacity-50"
                >
                  Previous reports
                </button>
                <span className="text-sm text-slate-400">
                  Showing {offset + 1}–{offset + data.items.length}
                </span>
                <button
                  type="button"
                  disabled={!data.has_more || isFetching}
                  onClick={() => setOffset((current) => current + 20)}
                  className="rounded-lg border border-slate-700 px-4 py-2 text-sm disabled:opacity-50"
                >
                  More reports
                </button>
              </nav>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

function ReportSection({ title, reportType, reports, emptyText }) {
  const items = reports.filter((report) => report.report_type === reportType)

  return (
    <section aria-labelledby={`${reportType.toLowerCase()}-reports-heading`}>
      <h2 id={`${reportType.toLowerCase()}-reports-heading`} className="text-xl font-bold">
        {title}
      </h2>
      {items.length === 0 ? (
        <p className="mt-3 text-sm text-slate-400">{emptyText}</p>
      ) : (
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {items.map((report) => (
            <Link
              key={report.report_id}
              to={`/reports/${report.report_id}`}
              className="rounded-xl border border-slate-700 p-5 hover:border-cyan-400"
            >
              <div className="flex justify-between gap-3">
                <span className="font-semibold">{report.category}</span>
                <span className="text-xs text-slate-400">{report.status}</span>
              </div>
              <p className="mt-3 line-clamp-2 text-sm text-slate-300">
                {report.public_description}
              </p>
            </Link>
          ))}
        </div>
      )}
    </section>
  )
}

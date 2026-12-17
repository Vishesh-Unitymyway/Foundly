import { ReportForm } from './ReportForm'

export function CreateReportPage({ reportType }) {
  return (
    <div className="max-w-3xl">
      <h1 className="text-3xl font-bold">
        Report a {reportType.toLowerCase()} item
      </h1>
      <p className="mt-2 text-slate-400">
        Share public details that may help identify the item. Keep sensitive identifying details private.
      </p>
      <div className="mt-8">
        <ReportForm reportType={reportType} />
      </div>
    </div>
  )
}

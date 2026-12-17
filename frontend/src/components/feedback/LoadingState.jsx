export function LoadingState({ label = 'Loading...' }) {
  return (
    <div role="status" className="rounded-xl border border-slate-800 bg-slate-900 p-6 text-slate-300">
      {label}
    </div>
  )
}

export function EmptyState({ title, description }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-700 p-8 text-center">
      <h2 className="font-semibold text-slate-100">{title}</h2>
      {description && <p className="mt-2 text-sm text-slate-400">{description}</p>}
    </div>
  )
}

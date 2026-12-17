export function ErrorState({ title = 'Something went wrong', message }) {
  return (
    <div role="alert" className="rounded-xl border border-red-900 bg-red-950/40 p-5">
      <h2 className="font-semibold text-red-200">{title}</h2>
      {message && <p className="mt-1 text-sm text-red-300">{message}</p>}
    </div>
  )
}

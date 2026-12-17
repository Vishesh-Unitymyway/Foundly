import { Link } from 'react-router-dom'

export function AuthShell({ title, children }) {
  return (
    <main className="min-h-screen bg-slate-950 px-5 text-slate-100">
      <div className="mx-auto max-w-md py-16">
        <Link to="/" className="text-sm font-bold tracking-[0.2em] text-cyan-400">FOUNDLY</Link>
        <section className="mt-8 rounded-2xl border border-slate-800 bg-slate-900 p-6">
          <h1 className="mb-5 text-2xl font-bold">{title}</h1>
          {children}
        </section>
      </div>
    </main>
  )
}

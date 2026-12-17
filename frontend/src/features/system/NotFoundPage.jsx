import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-5 text-slate-100">
      <div className="text-center">
        <p className="text-sm text-cyan-400">404</p>
        <h1 className="mt-2 text-3xl font-bold">Page not found</h1>
        <Link to="/" className="mt-5 inline-block text-cyan-400">Return home</Link>
      </div>
    </main>
  )
}

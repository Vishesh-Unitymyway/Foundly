import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ErrorState } from '../../components/feedback/ErrorState'
import { LoadingState } from '../../components/feedback/LoadingState'
import { listVenues } from '../../services/api/venues'

export function OrganizationsPage() {
  const [search, setSearch] = useState('')
  const organizations = useQuery({
    queryKey: ['venues', 'active', search],
    queryFn: () => listVenues({ search, limit: 100 }),
  })

  return (
    <main className="min-h-screen bg-slate-950 px-5 py-12 text-slate-100">
      <section className="mx-auto max-w-5xl">
        <Link to="/" className="text-sm text-cyan-300">FOUNDLY</Link>
        <h1 className="mt-6 text-3xl font-bold">Find an organization</h1>
        <p className="mt-2 text-slate-400">
          Choose where you lost or found an item. You do not need to be a member of that organization.
        </p>
        <Link
          to="/organizations/apply"
          className="mt-5 inline-flex rounded-lg border border-cyan-700 px-4 py-2 text-sm font-semibold text-cyan-200"
        >
          Register an organization
        </Link>
        <label htmlFor="organization-search" className="mt-8 block text-sm font-medium">
          Search organizations
        </label>
        <input
          id="organization-search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-900 px-4 py-3"
          placeholder="Organization name"
        />
        {organizations.isLoading && <div className="mt-6"><LoadingState label="Loading organizations..." /></div>}
        {organizations.error && <div className="mt-6"><ErrorState message={organizations.error.message} /></div>}
        {organizations.data?.items.length === 0 && (
          <p className="mt-6 rounded-xl border border-slate-800 p-6 text-slate-400">
            No active organizations found.
          </p>
        )}
        {organizations.data?.items.length > 0 && (
          <div className="mt-6 grid gap-4 sm:grid-cols-2">
            {organizations.data.items.map((organization) => (
              <article key={organization.venue_id} className="rounded-xl border border-slate-800 p-5">
                <h2 className="text-lg font-semibold">{organization.name}</h2>
                {organization.organization_type && (
                  <p className="mt-1 text-sm text-cyan-200">{organization.organization_type}</p>
                )}
                {organization.address && (
                  <p className="mt-2 text-sm text-slate-400">{organization.address}</p>
                )}
                {organization.lost_found_info && (
                  <p className="mt-3 text-sm text-slate-300">{organization.lost_found_info}</p>
                )}
                <div className="mt-5 flex flex-wrap gap-3">
                  <Link
                    to={`/reports/lost/new?venue_id=${encodeURIComponent(organization.venue_id)}`}
                    className="rounded-lg bg-cyan-400 px-4 py-2 text-sm font-semibold text-slate-950"
                  >
                    Report lost item
                  </Link>
                  <Link
                    to={`/reports/found/new?venue_id=${encodeURIComponent(organization.venue_id)}`}
                    className="rounded-lg border border-slate-700 px-4 py-2 text-sm"
                  >
                    Report found item
                  </Link>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </main>
  )
}

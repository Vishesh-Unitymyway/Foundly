import { useAuth } from '../auth/useAuth'

export function ProfilePage() {
  const { user } = useAuth()
  return (
    <div className="max-w-2xl">
      <h1 className="text-3xl font-bold">Profile</h1>
      <div className="mt-6 rounded-xl border border-slate-800 p-6">
        <dl className="grid gap-5">
          <ProfileField label="Display name" value={user?.displayName} />
          <ProfileField label="Email" value={user?.email} />
          <ProfileField label="Application role" value={user?.role} />
          <ProfileField
            label="Venue access"
            value={user?.authorisedVenueIds?.join(', ') || 'No venue access'}
          />
        </dl>
      </div>
    </div>
  )
}

function ProfileField({ label, value }) {
  return (
    <div>
      <dt className="text-sm text-slate-500">{label}</dt>
      <dd className="mt-1 font-medium text-slate-200">{value || 'Not available'}</dd>
    </div>
  )
}

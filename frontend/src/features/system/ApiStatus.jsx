import { useEffect, useState } from 'react'
import { getHealth } from '../../services/api/health'

export function ApiStatus() {
  const [status, setStatus] = useState('checking')

  useEffect(() => {
    getHealth()
      .then(() => setStatus('available'))
      .catch(() => setStatus('unavailable'))
  }, [])

  const label = {
    checking: 'Checking API...',
    available: 'API available',
    unavailable: 'API unavailable',
  }[status]

  return (
    <p className="mt-8 inline-flex rounded-full border border-slate-700 px-4 py-2 text-sm text-slate-300">
      <span className="mr-2" aria-hidden="true">
        {status === 'available' ? '●' : status === 'checking' ? '◌' : '○'}
      </span>
      {label}
    </p>
  )
}

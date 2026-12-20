import { apiRequest } from './client'

export function listVerifiedOrganizations({ search, limit = 50 } = {}) {
  const params = new URLSearchParams({ limit: String(limit) })
  if (search?.trim()) params.set('search', search.trim())
  return apiRequest(`/api/v1/organizations?${params}`)
}

import { apiRequest } from './client'

export function listVenues({ search = '', limit = 20, nextToken } = {}) {
  const params = new URLSearchParams({ limit: String(limit) })
  if (search.trim()) params.set('search', search.trim())
  if (nextToken) params.set('next_token', nextToken)
  return apiRequest(`/api/v1/venues?${params}`)
}

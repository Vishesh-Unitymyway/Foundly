import { apiRequest } from './client'

export function submitClaim(foundReportId, payload) {
  return apiRequest(`/api/v1/found-reports/${encodeURIComponent(foundReportId)}/claims`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function listMyClaims() {
  return apiRequest('/api/v1/claims/mine')
}

export function getClaim(claimId) {
  return apiRequest(`/api/v1/claims/${encodeURIComponent(claimId)}`)
}

export function updateClaim(claimId, payload) {
  return apiRequest(`/api/v1/claims/${encodeURIComponent(claimId)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

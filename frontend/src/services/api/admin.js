import { apiRequest } from './client'

export function listAdminClaims() {
  return apiRequest('/api/v1/admin/claims')
}

export function listOrganizationReports() {
  return apiRequest('/api/v1/admin/reports')
}

export function listOrganizationMatches() {
  return apiRequest('/api/v1/admin/matches')
}

export function reviewClaim(claimId, decision, reviewerNotes = '') {
  return apiRequest(`/api/v1/admin/claims/${encodeURIComponent(claimId)}/review`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ decision, reviewer_notes: reviewerNotes }),
  })
}

export function previewClaimEvidence(claimId, objectKey) {
  return apiRequest(`/api/v1/admin/claims/${encodeURIComponent(claimId)}/evidence/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ object_key: objectKey }),
  })
}

export function confirmCustody(foundReportId) {
  return apiRequest(
    `/api/v1/admin/found-reports/${encodeURIComponent(foundReportId)}/confirm-custody`,
    { method: 'POST' },
  )
}

export function createHandover(foundReportId) {
  return apiRequest(
    `/api/v1/admin/found-reports/${encodeURIComponent(foundReportId)}/handover-sessions`,
    { method: 'POST' },
  )
}

export function completeHandover(sessionId, code) {
  return apiRequest(
    `/api/v1/admin/handover-sessions/${encodeURIComponent(sessionId)}/complete`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    },
  )
}

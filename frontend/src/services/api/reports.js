import { apiRequest } from './client'

export function createReport(payload, idempotencyKey) {
  return apiRequest('/api/v1/reports', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Idempotency-Key': idempotencyKey,
    },
    body: JSON.stringify(payload),
  })
}

export function listMyReports({ limit = 20, offset = 0 } = {}) {
  return apiRequest(`/api/v1/reports/mine?limit=${limit}&offset=${offset}`)
}

export function getReport(reportId) {
  return apiRequest(`/api/v1/reports/${encodeURIComponent(reportId)}`)
}

export function cancelReport(reportId) {
  return apiRequest(`/api/v1/reports/${encodeURIComponent(reportId)}/cancel`, {
    method: 'POST',
  })
}

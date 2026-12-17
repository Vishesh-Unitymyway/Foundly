import { apiRequest } from './client'

export function listReportMatches(reportId, limit = 20) {
  return apiRequest(
    `/api/v1/reports/${encodeURIComponent(reportId)}/matches?limit=${limit}`,
  )
}

export function listMyMatchNotifications() {
  return apiRequest('/api/v1/reports/matches/mine')
}

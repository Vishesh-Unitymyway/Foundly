import { apiRequest } from './client'

export function listNotifications({ limit = 25, nextToken } = {}) {
  const params = new URLSearchParams({ limit: String(limit) })
  if (nextToken) params.set('next_token', nextToken)
  return apiRequest(`/api/v1/notifications?${params}`)
}

export function markNotificationRead(notificationId) {
  return apiRequest(`/api/v1/notifications/${encodeURIComponent(notificationId)}/read`, {
    method: 'POST',
  })
}

import { apiRequest } from './client'

export function getMyProfile() {
  return apiRequest('/api/v1/users/me')
}

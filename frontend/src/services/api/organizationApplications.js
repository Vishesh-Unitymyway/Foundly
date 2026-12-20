import { apiRequest } from './client'

const basePath = '/api/v1/organization-applications'

export async function uploadOrganizationDocument(file) {
  const presign = await apiRequest(`${basePath}/documents/presign`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      content_type: file.type,
      size_bytes: file.size,
    }),
  })
  const response = await fetch(presign.upload_url, {
    method: 'PUT',
    headers: {
      'Content-Type': file.type,
      'x-amz-tagging': 'lifecycle=staged',
    },
    body: file,
  })
  if (!response.ok) {
    throw new Error(`Could not upload ${file.name}. Please try again.`)
  }
  return { object_key: presign.object_key, filename: file.name }
}

export function submitOrganizationApplication(application) {
  return apiRequest(basePath, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(application),
  })
}

export function getOrganizationApplication(applicationId) {
  return apiRequest(`${basePath}/${encodeURIComponent(applicationId)}`)
}

export function resendOrganizationEmailVerification(applicationId) {
  return apiRequest(
    `${basePath}/${encodeURIComponent(applicationId)}/resend-verification`,
    { method: 'POST' },
  )
}

export function verifyOrganizationEmail(applicationId, token) {
  return apiRequest(`${basePath}/${encodeURIComponent(applicationId)}/verify-email`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token }),
  })
}

const adminPath = '/api/v1/platform-admin/organization-applications'

export function listOrganizationApplications(nextToken) {
  const query = nextToken ? `?next_token=${encodeURIComponent(nextToken)}` : ''
  return apiRequest(`${adminPath}${query}`)
}

export function getOrganizationApplicationForReview(applicationId) {
  return apiRequest(`${adminPath}/${encodeURIComponent(applicationId)}`)
}

export function previewOrganizationDocument(applicationId, documentId) {
  return apiRequest(
    `${adminPath}/${encodeURIComponent(applicationId)}/documents/${encodeURIComponent(documentId)}/preview`,
    { method: 'POST' },
  )
}

export function approveOrganizationApplication(applicationId) {
  return apiRequest(`${adminPath}/${encodeURIComponent(applicationId)}/approve`, {
    method: 'POST',
  })
}

export function rejectOrganizationApplication(applicationId, reason) {
  return apiRequest(`${adminPath}/${encodeURIComponent(applicationId)}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reason }),
  })
}

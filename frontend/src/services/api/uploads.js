import { apiRequest } from './client'

export async function uploadReportImage(file) {
  if (!['image/jpeg', 'image/png', 'image/gif', 'image/webp'].includes(file.type)) {
    throw new Error('This file type is not supported. Choose a JPEG, PNG, GIF, or WebP image.')
  }
  if (file.size === 0) {
    throw new Error('This image is empty. Choose another file.')
  }
  if (file.size > 10 * 1024 * 1024) {
    throw new Error('This image is larger than 10 MB. Choose a smaller file.')
  }

  const presigned = await apiRequest('/api/v1/uploads/presign', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      filename: file.name,
      mime_type: file.type,
      size_bytes: file.size,
    }),
  })

  let uploadResponse
  try {
    uploadResponse = await fetch(presigned.upload_url, {
      method: 'PUT',
      headers: { 'Content-Type': file.type },
      body: file,
    })
  } catch {
    throw new Error(
      `We could not reach the photo upload service for "${file.name}". Check your connection and try again, or remove the photo and submit without it.`,
    )
  }
  if (!uploadResponse.ok) {
    if ([403, 404, 410].includes(uploadResponse.status)) {
      throw new Error('The photo upload link expired. Please submit the report again.')
    }
    if (uploadResponse.status === 413) {
      throw new Error('This image is too large to upload. Choose a smaller file.')
    }
    throw new Error(
      `We could not upload "${file.name}" (server error ${uploadResponse.status}). Please try again or remove the photo and submit without it.`,
    )
  }
  return presigned.object_key
}

import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiRequest } from './client'
import { uploadReportImage } from './uploads'

vi.mock('./client', () => ({
  apiRequest: vi.fn(),
}))

describe('uploadReportImage', () => {
  afterEach(() => {
    vi.clearAllMocks()
    vi.unstubAllGlobals()
  })

  it('explains when a photo upload cannot reach S3', async () => {
    apiRequest.mockResolvedValue({
      upload_url: 'https://uploads.example.test/photo',
      object_key: 'users/user/reports/photo.jpg',
    })
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    await expect(
      uploadReportImage(new File(['image'], 'photo.jpg', { type: 'image/jpeg' })),
    ).rejects.toThrow('We could not reach the photo upload service')
  })

  it('rejects unsupported image types before requesting an upload URL', async () => {
    await expect(
      uploadReportImage(new File(['text'], 'notes.txt', { type: 'text/plain' })),
    ).rejects.toThrow('This file type is not supported')
    expect(apiRequest).not.toHaveBeenCalled()
  })
})

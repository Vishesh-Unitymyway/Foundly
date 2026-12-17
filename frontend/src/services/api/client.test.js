import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiRequest } from './client'

vi.mock('aws-amplify/auth', () => ({
  fetchAuthSession: vi.fn().mockResolvedValue({}),
}))

describe('apiRequest errors', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('turns API validation details into a readable message', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 422,
      json: async () => ({
        detail: [{ msg: 'String should have at least 10 characters' }],
      }),
    }))

    await expect(apiRequest('/api/v1/reports')).rejects.toThrow(
      'Please check the information you entered: String should have at least 10 characters.',
    )
  })

  it('explains that an expired sign-in needs to be refreshed', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      json: async () => ({}),
    }))

    await expect(apiRequest('/api/v1/reports/mine')).rejects.toThrow(
      'Your sign-in has expired. Please sign in again and retry.',
    )
  })
})

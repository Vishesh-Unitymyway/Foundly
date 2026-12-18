import { afterEach, describe, expect, it, vi } from 'vitest'
import { Amplify } from 'aws-amplify'
import { fetchAuthSession } from 'aws-amplify/auth'
import { configureCognito, cognitoSignIn } from './cognito'

vi.mock('aws-amplify/auth', async (importOriginal) => {
  const actual = await importOriginal()
  return { ...actual, signIn: vi.fn() }
})

describe('Cognito configuration', () => {
  afterEach(() => {
    vi.unstubAllEnvs()
    vi.restoreAllMocks()
  })

  it('configures Cognito without requiring a separate region variable', () => {
    vi.stubEnv('VITE_COGNITO_USER_POOL_ID', 'ap-south-1_example')
    vi.stubEnv('VITE_COGNITO_USER_POOL_CLIENT_ID', 'example-client')
    vi.stubEnv('VITE_AWS_REGION', '')

    const configure = vi.spyOn(Amplify, 'configure')
    expect(configureCognito()).toBe(true)
    expect(configure).toHaveBeenCalledWith({
      Auth: {
        Cognito: {
          userPoolId: 'ap-south-1_example',
          userPoolClientId: 'example-client',
        },
      },
    })
  })

  it('makes the configured global context available to Amplify Auth APIs', async () => {
    vi.stubEnv('VITE_COGNITO_USER_POOL_ID', 'ap-south-1_example')
    vi.stubEnv('VITE_COGNITO_USER_POOL_CLIENT_ID', 'example-client')
    configureCognito()

    await expect(fetchAuthSession()).resolves.toBeDefined()
  })

  it('explains which settings are missing instead of surfacing an Amplify context error', async () => {
    vi.stubEnv('VITE_COGNITO_USER_POOL_ID', '')
    vi.stubEnv('VITE_COGNITO_USER_POOL_CLIENT_ID', '')
    configureCognito()

    await expect(cognitoSignIn('person@example.com', 'password')).rejects.toThrow(
      'Set VITE_COGNITO_USER_POOL_ID and VITE_COGNITO_USER_POOL_CLIENT_ID in Amplify Hosting',
    )
  })
})

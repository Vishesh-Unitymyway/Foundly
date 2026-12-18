import { Amplify } from 'aws-amplify'
import {
  confirmSignUp,
  fetchAuthSession,
  resendSignUpCode,
  signIn,
  signOut,
  signUp,
} from 'aws-amplify/auth'

let isCognitoConfigured = false

export function configureCognito() {
  const userPoolId = import.meta.env.VITE_COGNITO_USER_POOL_ID
  const userPoolClientId = import.meta.env.VITE_COGNITO_USER_POOL_CLIENT_ID

  if (!userPoolId || !userPoolClientId) {
    isCognitoConfigured = false
    return false
  }

  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId,
        userPoolClientId,
      },
    },
  })
  isCognitoConfigured = true
  return true
}

function requireCognitoConfiguration() {
  if (!isCognitoConfigured) {
    throw new Error(
      'Sign-in is not configured yet. Set VITE_COGNITO_USER_POOL_ID and VITE_COGNITO_USER_POOL_CLIENT_ID in Amplify Hosting, then redeploy the frontend.',
    )
  }
}

export async function cognitoSignIn(email, password) {
  requireCognitoConfiguration()
  return signIn({ username: email, password })
}

export async function cognitoSignUp({ email, password, displayName }) {
  requireCognitoConfiguration()
  return signUp({
    username: email,
    password,
    options: {
      userAttributes: {
        email,
        name: displayName,
      },
    },
  })
}

export async function cognitoConfirmSignUp(email, code) {
  requireCognitoConfiguration()
  return confirmSignUp({ username: email, confirmationCode: code })
}

export async function cognitoResendSignUpCode(email) {
  requireCognitoConfiguration()
  return resendSignUpCode({ username: email })
}

export async function getCognitoSession() {
  requireCognitoConfiguration()
  return fetchAuthSession()
}

export async function cognitoSignOut() {
  requireCognitoConfiguration()
  await signOut()
}

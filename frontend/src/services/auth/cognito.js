import { Amplify } from 'aws-amplify'
import {
  confirmSignUp,
  fetchAuthSession,
  resendSignUpCode,
  signIn,
  signOut,
  signUp,
} from 'aws-amplify/auth'

export function configureCognito() {
  const userPoolId = import.meta.env.VITE_COGNITO_USER_POOL_ID
  const userPoolClientId = import.meta.env.VITE_COGNITO_USER_POOL_CLIENT_ID
  const region = import.meta.env.VITE_AWS_REGION

  if (!userPoolId || !userPoolClientId || !region) return false

  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId,
        userPoolClientId,
      },
    },
  })
  return true
}

export async function cognitoSignIn(email, password) {
  return signIn({ username: email, password })
}

export async function cognitoSignUp({ email, password, displayName }) {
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
  return confirmSignUp({ username: email, confirmationCode: code })
}

export async function cognitoResendSignUpCode(email) {
  return resendSignUpCode({ username: email })
}

export async function getCognitoSession() {
  return fetchAuthSession()
}

export async function cognitoSignOut() {
  await signOut()
}

// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The gateway session: who is signed in, signing in, and signing out.
 *
 * The gateway answers every API route but `/health` and `/v1/auth/*` with 401
 * until a session cookie is set (`POST /v1/auth/login`). The cookie is
 * httponly, so the console learns whether it has a session only by asking
 * `/v1/auth/me`. Every request goes through the platform's API client, so a
 * refused session is one `ApiError` whichever screen asked; on a screen's
 * request the client also sends the visitor to sign in, once.
 */

import { useQuery } from '@tanstack/react-query'

import { useAuthStore } from '../../app/stores/auth-store'
import { fetchResource, mutateResource } from '../../shared/lib/api-client'
import { ApiError } from '../../shared/lib/api-errors'
import {
  zCurrentUserResponse,
  zLoginResponse,
  zLogoutResponse,
} from '../../shared/api/generated/zod.gen'

export const CURRENT_USER_KEY = ['console', 'auth', 'me'] as const

/** True when `error` is the API refusing a request that has no session. */
export function isUnauthorizedError(error: unknown): boolean {
  return error instanceof ApiError && error.isUnauthorized()
}

export function useCurrentUser() {
  return useQuery({
    queryKey: CURRENT_USER_KEY,
    // The shared widgets ask the auth store what the role may do (useCan), so
    // the answer goes there too.
    queryFn: async () => {
      const user = await fetchResource('/auth/me', zCurrentUserResponse)
      useAuthStore.getState().setUser(user)
      return user
    },
    // A 401 is the answer, not a transient failure.
    retry: (failureCount, error) =>
      !isUnauthorizedError(error) && failureCount < 1,
    staleTime: Infinity,
  })
}

/** Sign in; the gateway sets the session cookie on success. */
export async function login(username: string, password: string): Promise<void> {
  await mutateResource('/auth/login', 'POST', zLoginResponse, {
    username,
    password,
  })
}

/** Sign out; the gateway clears the session cookie. */
export async function logout(): Promise<void> {
  try {
    await mutateResource('/auth/logout', 'POST', zLogoutResponse)
  } finally {
    useAuthStore.getState().clearUser()
  }
}

/**
 * Set a password with the one-time code an owner gave, and sign in: the code
 * names the person, so no username is sent. The gateway sets the session cookie.
 */
export async function welcome(values: { code: string; password: string; confirm: string }): Promise<void> {
  await mutateResource('/auth/welcome', 'POST', zLoginResponse, values)
}

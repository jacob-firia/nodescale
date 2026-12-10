// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { ReactElement, ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { PageSkeleton } from '@iot/ui/skeletons'

import { isUnauthorizedError, useCurrentUser } from './session'

/**
 * Renders the console only with a session; without one, sends the visitor to
 * `/login` and back here afterwards. Any other failure to ask (the gateway
 * restarting) lets the pages through to show their own errors, rather than
 * asking for a password that would not help.
 */
export function RequireSession({ children }: { readonly children: ReactNode }): ReactElement {
  const location = useLocation()
  const user = useCurrentUser()

  if (user.isPending) {
    return <PageSkeleton fullViewport label="Checking authentication" />
  }
  if (user.isError && isUnauthorizedError(user.error)) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }
  return <>{children}</>
}

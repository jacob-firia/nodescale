// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { PageSkeleton } from '@iot/ui/skeletons'
import { useAuthStore } from '../../app/stores/auth-store'
import { fetchResource } from '../lib/api-client'
import { zCurrentUserResponse } from '../api/generated/zod.gen'

interface AuthGuardProps {
  children: React.ReactNode
}

export function AuthGuard({ children }: AuthGuardProps) {
  const location = useLocation()
  const { isAuthenticated, setUser, clearUser } = useAuthStore()
  const [isChecking, setIsChecking] = useState(true)

  useEffect(() => {
    async function checkAuth() {
      try {
        const user = await fetchResource('/auth/me', zCurrentUserResponse)
        setUser(user)
      } catch {
        clearUser()
      } finally {
        setIsChecking(false)
      }
    }

    checkAuth()
  }, [setUser, clearUser])

  if (isChecking) {
    return <PageSkeleton fullViewport label="Checking authentication" />
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  return <>{children}</>
}

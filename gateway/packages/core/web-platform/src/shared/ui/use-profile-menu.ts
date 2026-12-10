// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'

import { mutateResource } from '../lib/api-client'
import { zLogoutResponse } from '../api/generated/zod.gen'
import { selectRole, useAuthStore } from '../../app/stores/auth-store'
import type { Role } from '../api/generated/types.gen'

export interface UseProfileMenuResult {
  username: string
  displayName: string | null
  userRole: Role | null
  onLogout: () => Promise<void>
}

export function useProfileMenu(): UseProfileMenuResult {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const user = useAuthStore(state => state.user)
  const userRole = useAuthStore(selectRole)
  const clearUser = useAuthStore(state => state.clearUser)

  const onLogout = useCallback(async () => {
    try {
      await mutateResource('/auth/logout', 'POST', zLogoutResponse)
    } catch (error) {
      console.error('Logout API error:', error)
    } finally {
      clearUser()
      queryClient.clear()
      navigate('/login')
    }
  }, [clearUser, navigate, queryClient])

  return {
    username: user?.username ?? 'User',
    displayName: user?.displayName ?? null,
    userRole,
    onLogout,
  }
}

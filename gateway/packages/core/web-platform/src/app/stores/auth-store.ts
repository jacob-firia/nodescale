// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Auth Store
 *
 * Zustand store for authentication state with localStorage persistence.
 * Stores user info for UI display purposes. Actual auth is managed via
 * httponly cookies set by the backend.
 */

import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { CurrentUserResponse } from '../../shared/api/generated/types.gen'
import type { Role } from '../../shared/lib/roles'

/**
 * The signed-in user as the gateway sends it. `role` is optional here so a
 * payload from an older gateway, or a user persisted before it, still fits.
 * Read it through `roleFromUser` / `useRole` (or `selectRole`), never directly.
 */
// The generated payload types `role` as the three roles; the store keeps it
// wider, since an older gateway sends none and an unknown value reads as viewer.
export type AuthUser = Omit<CurrentUserResponse, 'role' | 'can'> & {
  role?: Role | string | null
  can?: string[]
}

interface AuthState {
  user: AuthUser | null
  isAuthenticated: boolean
  setUser: (user: AuthUser) => void
  clearUser: () => void
}

export const useAuthStore = create<AuthState>()(
  persist(
    set => ({
      user: null,
      isAuthenticated: false,
      setUser: user => set({ user, isAuthenticated: true }),
      clearUser: () => set({ user: null, isAuthenticated: false }),
    }),
    {
      name: 'iot-gateway-auth',
      partialize: state => ({ user: state.user }),
    }
  )
)

/**
 * Whether the signed-in user is an administrator, meaning the owner role.
 * The gateway sends `isAdmin` equal to `role == "owner"`; when the payload
 * carries a role, that decides, so a stale flag can't outrank it. No user
 * (not signed in yet) reads as not an administrator.
 */
export function selectIsAdmin(state: AuthState): boolean {
  const role = state.user?.role
  if (role !== undefined && role !== null) return role === 'owner'
  return state.user?.isAdmin === true
}

/**
 * The signed-in user's role from the user payload, or null before a user is
 * known (or from a gateway too old to send one). A value that is not one of
 * the three reads as viewer (fail closed), as `roleFromUser` does.
 */
export function selectRole(state: AuthState): Role | null {
  const role = state.user?.role
  if (role === undefined || role === null) return null
  return role === 'viewer' || role === 'operator' || role === 'owner'
    ? role
    : 'viewer'
}

// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useAuthStore } from '../../app/stores/auth-store'
import { ROUTE_ROLES, type RouteOperation } from '../api/generated/route-roles.gen'
import type { Role } from '../api/generated/types.gen'
import { roleAtLeast } from '../lib/roles'

/**
 * Puts a user of `role` in the auth store, as signing in does, with the
 * operations the gateway would list for that role.
 */
export function signInAs(role: Role, username = role): void {
  const can = (Object.keys(ROUTE_ROLES) as RouteOperation[]).filter((op) =>
    roleAtLeast(role, ROUTE_ROLES[op])
  )
  useAuthStore.getState().setUser({
    username,
    displayName: username,
    isAdmin: role === 'owner',
    role,
    can,
  })
}

/** Empties the auth store, as signing out does. */
export function signOut(): void {
  useAuthStore.getState().clearUser()
}

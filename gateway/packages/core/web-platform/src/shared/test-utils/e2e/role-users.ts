// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Role } from '../../api/generated/types.gen'

/**
 * The users an `auth: 'roles'` gateway boots with, one per role, so a test
 * can sign in as each and see what that role is shown. Test-only passwords
 * for a throwaway gateway.
 */
export const ROLE_USERS: Readonly<
  Record<Role, { readonly username: string; readonly password: string }>
> = {
  viewer: { username: 'viewer', password: 'viewer-password-1' },
  operator: { username: 'operator', password: 'operator-password-1' },
  owner: { username: 'owner', password: 'owner-password-1' },
}

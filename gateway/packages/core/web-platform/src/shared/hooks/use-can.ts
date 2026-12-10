// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { selectRole, useAuthStore } from '../../app/stores/auth-store'
import { roleMayDo, type RouteOperation } from '../lib/roles'

/**
 * Whether the signed-in user's role may do `operation` (`'PUT
 * /api/v1/gateway/site-name'`), as the gateway decides it. A write control
 * asks this and hides or disables itself rather than offering a request the
 * gateway would refuse.
 */
export function useCan(operation: RouteOperation): boolean {
  const role = useAuthStore(selectRole)
  return roleMayDo(role, operation)
}

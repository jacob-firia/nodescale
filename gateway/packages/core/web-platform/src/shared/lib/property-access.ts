// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure helpers for deriving PropAccess bits from the backend's access enum.
 *
 * `property.access` on the generated API types is a string enum whose value
 * directly encodes the access bits:
 *   - contains 'read'        → R bit
 *   - contains 'write'       → W bit
 *   - ends with '_nv'        → NV bit (persistent)
 *   - ends with '_vol'       → VOLATILE bit (on-demand only — value is not
 *                              auto-emitted by firmware; user / handler must
 *                              trigger POST /api/v1/nodes/{id}/force-read)
 *
 * Separate from useSyncStatus (which owns live sync state) because access
 * is a property-definition attribute — it never changes and doesn't need
 * to be polled.
 */

import type { PropAccessEnum } from '../api/generated/types.gen'

export interface PropertyAccess {
  readonly isReadable: boolean
  readonly isWritable: boolean
  readonly isPersistent: boolean
  readonly isVolatile: boolean
}

export function derivePropertyAccess(access: PropAccessEnum): PropertyAccess {
  return {
    isReadable: access.includes('read'),
    isWritable: access.includes('write'),
    isPersistent: access.endsWith('_nv'),
    isVolatile: access.endsWith('_vol'),
  }
}

/**
 * Derive "edit should be disabled" from a PropertyDefinition's access enum
 * and the device's online state. RW_NV properties stay editable offline —
 * their write queues for reconnect delivery. RW-only properties are
 * disabled offline because firmware won't retain them and the write
 * would silently drop.
 */
export function isWriteDisabledOffline(
  access: PropAccessEnum,
  isOnline: boolean
): boolean {
  if (isOnline) return false
  return !derivePropertyAccess(access).isPersistent
}

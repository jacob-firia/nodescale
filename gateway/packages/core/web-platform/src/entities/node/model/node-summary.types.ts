// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Timestamp } from '../../../shared/lib/timestamp'
import type { DeviceRoleFlags } from '../../../device-registry/contract'
import type { NodeStatusDomain } from './node-icons.types'

/**
 * Domain mirror of NodeSummaryFlat from the generated API types.
 *
 * ui/ and data/ layers use this instead of importing from the generated
 * `types.gen`, which keeps the domain layer free of codegen churn;
 * structural compatibility is enforced by TypeScript at the call sites that
 * build one from a fetched row.
 *
 * Only the fields every product's node has, and that a framework consumer
 * reads, are mirrored: a pack's own readings stay on the pack's own view
 * model, even though the flat summary this mirrors carries them.
 *
 * `roles` is the capability vocabulary: an OPEN map keyed by canonical role
 * name, so it carries a pack-contributed role without this type naming one.
 * Read a capability off `roles`.
 */
export type NodeSummaryDomainEntry = {
  readonly id: string
  readonly name: string
  readonly macAddress: string
  readonly ipAddress: string | null
  readonly pollCount: number | null
  readonly responseCount: number | null
  readonly registrationTime: Timestamp | null
  readonly building: string | null
  readonly floor: string | null
  readonly room: string | null
  readonly zone: string | null
  readonly online: boolean
  readonly lastSeen: Timestamp | null
  readonly signalStrength: number | null
  readonly batteryLevel: number | null
  readonly batterySoc: number | null
  readonly uptime: number | null
  readonly lat: number | null
  readonly lng: number | null
  readonly doId: boolean | null
  readonly roles: DeviceRoleFlags
  readonly primaryTemp: number | null
  readonly tempSensorCount: number
  readonly alarmingSensorIds: ReadonlyArray<number>
  readonly activeAlarmCount: number
  readonly hasUnacknowledged: boolean
  readonly nodeStatus: NodeStatusDomain
  /**
   * An indicator lamp's state ('R', 'Y', 'G' or 'Off'), present only when the
   * product's devices report one; the core serves none.
   */
  readonly lampStatus?: string | null
  readonly fwMainCur: number | null
  readonly fwCoprocCur: number | null
  readonly isCommissioned: boolean
  readonly isDetached: boolean
  /** False when the operator took the device out of service. */
  readonly inService: boolean
  readonly commissionedAt: Timestamp | null
  readonly commissionedBy: string | null
}

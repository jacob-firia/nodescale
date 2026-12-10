// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The gateway's facts API as the core reads it, and the route of a node the
 * tools act on. The tools never compute what these routes serve: a value's
 * unit, a node's checklist or an alarm's severity comes from the gateway, so
 * an agent and the console agree.
 */

import type { GatewayTransport } from '../host.js'
import { get } from './client.js'

/**
 * Where a written value stands, as the gateway's sync state words it: a
 * persistent write is `pending` until the node echoes it (`synced`) and
 * `offline` while the node cannot be reached; a one-shot write is `sent`,
 * then `synced` or `error`.
 */
export type SyncStatus = 'synced' | 'pending' | 'sent' | 'error' | 'offline'

export interface SnapshotValue {
  readonly value?: unknown
  readonly label?: string
  readonly unit?: string
  readonly desired?: unknown
  readonly syncStatus?: SyncStatus
  readonly stuck?: boolean
}

export interface SnapshotAlarm {
  readonly alarmId: number
  readonly type: string
  readonly message: string
  readonly severity: 'critical' | 'warning' | 'info'
  readonly startedAt: string
  readonly acknowledged: boolean
  /** Its cause has cleared; only then can it be acknowledged, which archives it. */
  readonly returnedToNormal: boolean
}

export interface ChecklistItem {
  /** `in_service`: the node's in-service flag, for a kind that has one (last in the list). */
  readonly kind: 'name' | 'setting' | 'in_service'
  readonly label: string
  readonly state: 'missing' | 'pending' | 'done'
  readonly featureSet?: string | null
  readonly propertyName?: string | null
  /**
   * The operation that completes this item, when an agent may run it: on the
   * in-service item, `put-in-service` only for a kind that declares its flag
   * moves no hardware. Absent, the item is a person's to complete.
   */
  readonly action?: 'put-in-service' | null
}

export interface SnapshotNode {
  readonly nodeId: string
  readonly name: string
  readonly deviceId: string
  readonly online: boolean
  readonly quality: string
  readonly values: Readonly<
    Record<string, Readonly<Record<string, SnapshotValue>>>
  >
  readonly alarms: readonly SnapshotAlarm[]
  readonly checklist: {
    readonly complete: boolean
    readonly items: readonly ChecklistItem[]
  }
}

export interface SiteSnapshot {
  readonly asOf: string
  readonly nodes: readonly SnapshotNode[]
}

export interface InstalledPack {
  readonly id: string
  readonly version: string
}

export interface GatewayVersion {
  readonly version: string
  readonly coreVersion?: string
  readonly packContract?: string | null
  readonly packs?: readonly InstalledPack[]
}

export interface PackTopicSummary {
  readonly name: string
  readonly summary: string
  readonly kind: 'guide' | 'operation' | null
}

export interface PackGuide {
  readonly id: string
  readonly topics: readonly PackTopicSummary[]
}

export interface PackTopic extends PackTopicSummary {
  readonly packId: string
  readonly body: string
}

/** A node's route on the gateway: its history, writes and operations are under it. */
export const nodePath = (nodeId: string): string =>
  `/api/v1/nodes/${encodeURIComponent(nodeId)}`

/** A pack topic's name where a framework topic's could be: `pack/topic`. */
export const topicKey = (packId: string, name: string): string =>
  `${packId}/${name}`

/** The pack and topic a `pack/topic` name means, or undefined for a name with no pack. */
export function parseTopicKey(
  key: string
): { readonly packId: string; readonly name: string } | undefined {
  const slash = key.indexOf('/')
  if (slash < 0) return undefined
  return { packId: key.slice(0, slash), name: key.slice(slash + 1) }
}

export const snapshot = (
  t: GatewayTransport,
  gatewayId: string
): Promise<SiteSnapshot> =>
  get<SiteSnapshot>(t, gatewayId, '/api/v1/facts/snapshot')

export const version = (
  t: GatewayTransport,
  gatewayId: string
): Promise<GatewayVersion> =>
  get<GatewayVersion>(t, gatewayId, '/api/v1/system/version')

export const packGuides = (
  t: GatewayTransport,
  gatewayId: string
): Promise<PackGuide[]> => get<PackGuide[]>(t, gatewayId, '/api/v1/facts/packs')

export const packTopic = (
  t: GatewayTransport,
  gatewayId: string,
  packId: string,
  name: string
): Promise<PackTopic> =>
  get<PackTopic>(
    t,
    gatewayId,
    `/api/v1/facts/packs/${encodeURIComponent(packId)}/topics/${encodeURIComponent(name)}`
  )

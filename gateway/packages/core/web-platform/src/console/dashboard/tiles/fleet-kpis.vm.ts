// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * KPI view models for the console dashboard's Tier-1 stat row.
 *
 * Each builder is pure: it takes a generic API payload and returns a
 * render-ready `KpiVm`. The tile maps `tone` → color/icon at render time, so the
 * view model stays free of React/Mantine and is unit-testable. Covers the four
 * glance metrics of a credible monitoring product — alarm load, fleet
 * connectivity, asset-tag presence, and OTA activity.
 */

import type {
  AlarmCountsResponse,
  AssetTagSummary,
  RolloutSummary,
} from '../../../shared/api/generated/types.gen'
import type { Tone } from '../../ui/tones'
import { isActiveRolloutStatus } from './firmware-rollout.vm'

// Each builder declares exactly the fields it reads; the full generated types
// the containers pass are assignable to these narrower shapes.
type AlarmCountsInput = Pick<
  AlarmCountsResponse,
  'activeUnacknowledged' | 'activeAcknowledged'
>
/**
 * A device off the platform's view-model list, whose variants are open to the
 * kinds that contribute them; this reads the generic view model's
 * `isOnline`, `batterySoc` and `nodeStatus`, which every variant carries.
 */
type DeviceInput = Readonly<Record<string, unknown>>
type TagInput = Pick<AssetTagSummary, 'freshness'>
type RolloutInput = Pick<RolloutSummary, 'status' | 'hadFailures'>

export interface KpiVm {
  readonly value: string
  readonly label: string
  /** Secondary line under the label, or null to omit. */
  readonly description: string | null
  /** Where the secondary line links to, when it is a link. */
  readonly descriptionTo?: string
  readonly tone: Tone
}

/** Active alarms (unacknowledged + acknowledged-but-active) with ack breakdown. */
export function toAlarmsKpi(counts: AlarmCountsInput | undefined): KpiVm {
  const unacked = counts?.activeUnacknowledged ?? 0
  const acked = counts?.activeAcknowledged ?? 0
  const active = unacked + acked
  const tone: Tone = unacked > 0 ? 'critical' : acked > 0 ? 'warning' : 'normal'
  const description =
    active === 0
      ? 'All clear'
      : unacked > 0
        ? `${unacked} unacknowledged`
        : `${acked} acknowledged`
  return { value: String(active), label: 'Active Alarms', description, tone }
}

/** The Site List filtered to the nodes whose setup is not finished. */
export const SETUP_DEVICES_PATH = '/devices?status=pending'

/**
 * Online / total device count, with average state-of-charge when reported.
 * While every device is online and some are still being set up (status
 * `pending`), the sub-line says how many instead, and links to them.
 */
export function toDevicesOnlineKpi(devices: readonly DeviceInput[]): KpiVm {
  const total = devices.length
  const online = devices.filter(d => d['isOnline'] === true).length
  const inSetup = devices.filter(d => d['nodeStatus'] === 'pending').length
  const socs = devices
    .map(d => d['batterySoc'])
    .filter((s): s is number => typeof s === 'number' && Number.isFinite(s))
  const avgSoc =
    socs.length > 0
      ? Math.round(socs.reduce((sum, s) => sum + s, 0) / socs.length)
      : null

  let tone: Tone = 'normal'
  if (total === 0) tone = 'neutral'
  else if (online === 0) tone = 'critical'
  else if (online < total) tone = 'warning'

  const description =
    total === 0
      ? 'No devices registered'
      : avgSoc !== null
        ? `Avg battery ${avgSoc}%`
        : `${total - online} offline`

  const value = total === 0 ? '—' : `${online} / ${total}`
  if (total > 0 && online === total && inSetup > 0) {
    return {
      value,
      label: 'Devices Online',
      description: `${inSetup} in setup`,
      descriptionTo: SETUP_DEVICES_PATH,
      tone,
    }
  }
  return { value, label: 'Devices Online', description, tone }
}

const PRESENT_FRESHNESS = new Set(['live', 'recent'])

/** Asset tags currently present (live or recently seen) out of all tracked. */
export function toTagsPresentKpi(tags: readonly TagInput[]): KpiVm {
  const present = tags.filter(t => PRESENT_FRESHNESS.has(t.freshness)).length
  const total = tags.length
  const description =
    total === 0
      ? 'No tags tracked'
      : present === total
        ? 'All tags in range'
        : `${total} tracked`
  return {
    value: String(present),
    label: 'Asset Tags Present',
    description,
    tone: total === 0 ? 'neutral' : 'normal',
  }
}

/** In-flight firmware rollouts, flagged when any is accumulating failures. */
export function toActiveRolloutsKpi(rollouts: readonly RolloutInput[]): KpiVm {
  const active = rollouts.filter(r => isActiveRolloutStatus(r.status))
  const failing = active.some(r => r.hadFailures)
  const description =
    active.length === 0
      ? 'None in progress'
      : failing
        ? 'Failures detected'
        : `${rollouts.length} total`
  return {
    value: String(active.length),
    label: 'Active Rollouts',
    description,
    tone: active.length === 0 ? 'neutral' : failing ? 'warning' : 'normal',
  }
}

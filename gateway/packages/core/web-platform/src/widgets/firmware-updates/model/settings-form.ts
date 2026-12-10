// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The Config tab's form: every firmware setting the gateway keeps, in the
 * order the page lists them, with its limits. Pure.
 *
 * Two groups. TFTP: how a rollout paces and retries (applying a multicast
 * installs node by node at the same pace, from what each node staged). Multicast: each mesh's rate and fragment size, one row per
 * mesh, so every value in force shows, default or not.
 */

import type { FirmwareSettingsOutput } from '../../../shared/api/generated/types.gen'

export type FirmwareSettings = FirmwareSettingsOutput
export type SettingKey = keyof FirmwareSettings

interface FieldBase {
  readonly key: SettingKey
  readonly label: string
  readonly description: string
}

export type SettingField =
  | (FieldBase & { readonly kind: 'switch' })
  | (FieldBase & {
      readonly kind: 'number'
      readonly min: number
      readonly max: number
      readonly step: number
      /** Decimal places; 0 for a whole number. */
      readonly decimals: number
      /** "s", "packets/s", "bytes". */
      readonly unit: string
      /** A fragment is a whole number of 4-byte flash words. */
      readonly multipleOf?: number
      /** Above the minimum, not at it (a rate of zero sends nothing). */
      readonly aboveMin?: boolean
    })

export interface SettingGroup {
  readonly title: string
  readonly description: string
  readonly fields: readonly SettingField[]
}

const FRAG = {
  kind: 'number',
  min: 4,
  max: 1208,
  step: 4,
  decimals: 0,
  unit: 'bytes',
  multipleOf: 4,
} as const

const RATE =
  'Fragments a second. A higher rate finishes sooner and leaves less airtime for the mesh’s polls; the multicast’s screen warns when its polls suffer.'

const FRAG_NOTE =
  'Smaller fragments can make delivery more reliable, especially in deep networks, at the cost of a slower download. For a large image the gateway may use a larger fragment, since a receiver can hold at most 1024 fragments.'

export const SETTING_GROUPS: readonly SettingGroup[] = [
  {
    title: 'TFTP',
    description: 'Node by node: each node fetches its image over TFTP and installs it.',
    fields: [
      {
        key: 'maxConcurrent',
        label: 'Nodes at a time',
        description: 'How many nodes download at once.',
        kind: 'number',
        min: 1,
        max: 50,
        step: 1,
        decimals: 0,
        unit: '',
      },
      {
        key: 'autoRetryEnabled',
        label: 'Retry failed nodes automatically',
        description:
          'When on, a node’s failed or timed-out step is tried again after the delay, up to the retries below; then the node fails. When off, nothing is retried until you retry the update’s failed nodes yourself.',
        kind: 'switch',
      },
      {
        key: 'maxRetries',
        label: 'Retries per node',
        description: 'How many times a node’s step is tried again before the node fails.',
        kind: 'number',
        min: 0,
        max: 10,
        step: 1,
        decimals: 0,
        unit: '',
      },
      {
        key: 'autoRetryDelaySec',
        label: 'Retry delay',
        description: 'How long after a failure the step is tried again.',
        kind: 'number',
        min: 60,
        max: 3600,
        step: 60,
        decimals: 0,
        unit: 's',
      },
      {
        key: 'commitRejoinTimeoutSec',
        label: 'Rejoin wait',
        description:
          'How long to wait for a node to rejoin its mesh after it commits its new image. While it waits, the node holds one of the nodes-at-a-time slots. When the wait runs out, the node is marked a connectivity failure and its slot goes to the next node. If it rejoins while the update is still running, the update picks it up again without using a retry.',
        kind: 'number',
        min: 300,
        max: 7200,
        step: 60,
        decimals: 0,
        unit: 's',
      },
    ],
  },
  {
    title: 'Multicast',
    description:
      'One image sent once to every chosen node on one mesh, which each stage. Each mesh has its own pace. Parity follows every pass, so a node can rebuild a fragment it lost. Applying a multicast installs the staged image node by node at the pace and with the retries set above. A node that did not stage the whole image falls back to TFTP download.',
    fields: [
      {
        key: 'wisunRatePps',
        label: 'Rate · Wi-SUN',
        description: RATE,
        kind: 'number',
        min: 0,
        max: 4,
        step: 0.05,
        decimals: 2,
        unit: 'packets/s',
        aboveMin: true,
      },
      {
        key: 'threadRatePps',
        label: 'Rate · Thread',
        description: RATE,
        kind: 'number',
        min: 0,
        max: 3.6,
        step: 0.05,
        decimals: 2,
        unit: 'packets/s',
        aboveMin: true,
      },
      {
        ...FRAG,
        key: 'wisunFragSize',
        label: 'Fragment size · Wi-SUN',
        description: FRAG_NOTE,
      },
      {
        ...FRAG,
        key: 'threadFragSize',
        label: 'Fragment size · Thread',
        description: FRAG_NOTE,
      },
    ],
  },
]

/** Why a value is refused, or null when the gateway takes it. */
export function fieldError(field: SettingField, value: unknown): string | null {
  if (field.kind === 'switch') return null
  if (typeof value !== 'number' || Number.isNaN(value)) return 'Required'
  const low = field.aboveMin ? value <= field.min : value < field.min
  if (low || value > field.max) {
    return field.aboveMin
      ? `Above ${field.min}, up to ${field.max}`
      : `${field.min} to ${field.max}`
  }
  if (field.decimals === 0 && !Number.isInteger(value)) return 'A whole number'
  if (field.multipleOf && value % field.multipleOf !== 0) {
    return `A multiple of ${field.multipleOf}`
  }
  return null
}

const ALL_FIELDS = SETTING_GROUPS.flatMap(g => g.fields)

export function isValidSettings(settings: FirmwareSettings): boolean {
  return ALL_FIELDS.every(f => fieldError(f, settings[f.key]) === null)
}

export function sameSettings(a: FirmwareSettings, b: FirmwareSettings): boolean {
  return ALL_FIELDS.every(f => a[f.key] === b[f.key])
}

/** A value as the page shows it: "0.5 packets/s", "300 s", "On". */
export function formatSetting(field: SettingField, value: unknown): string {
  if (field.kind === 'switch') return value ? 'On' : 'Off'
  if (typeof value !== 'number') return '—'
  const n = String(Number(value.toFixed(field.decimals)))
  return field.unit ? `${n} ${field.unit}` : n
}

// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The core-owned `'unknown'` device kind — the ONE member core owns.
 * Every app carries it, packs or not, so a device with no role
 * evidence (never polled → no role-bearing feature sets) still classifies,
 * renders, and validates. Render sites that miss a registered kind fall back to
 * this definition instead of blanking.
 *
 * The generic view-model schema, the fallback tab list, and the fallback
 * Overview view are all app-shaped (an app's generated `zGenericNodeViewModel`
 * and its own generic widget shells), so core ships a FACTORY rather than a
 * bound constant: each app builds its `'unknown'` definition from its own
 * generic renderings, keeping this package free of any app import. Behavior is
 * identical to today's hand-wired fallback — the factory only lifts the
 * assembly into the registry contract, it does not restyle anything.
 */
import type { ComponentType } from 'react'
import type { ZodTypeAny } from 'zod'
import { IconDeviceUnknown } from '@tabler/icons-react'
import type { PageHeaderTab } from '@iot/ui/atoms'

import type {
  DeviceKindDefinition,
  DeviceKindDetailPanelProps,
} from './contract'
import { UNKNOWN_DEVICE_KIND } from './contract'

/** The app-supplied renderings the core `'unknown'` definition wraps. */
export interface UnknownDeviceKindOptions {
  /** The app's generic device VM schema (`zGenericNodeViewModel`). */
  readonly vmSchema: ZodTypeAny
  /** The app's generic device-detail tab set (`UNKNOWN_TABS`). */
  readonly detailTabs: readonly PageHeaderTab[]
  /** The app's generic Overview view (`OverviewUnknownView`). */
  readonly overviewView: ComponentType
  /**
   * The app's generic device-list side-sheet panel. Optional: a list surface
   * with no panel for the unresolved case renders nothing there, which is the
   * same policy the fallback Overview follows — show only what a device with no
   * role evidence can actually support.
   */
  readonly listDetailPanel?: ComponentType<DeviceKindDetailPanelProps>
  /** Optional icon override; defaults to the neutral unknown-device glyph. */
  readonly icon?: ComponentType<{ size?: number }>
  /** Optional label override; defaults to `'Unknown'`. */
  readonly label?: string
  /** Optional badge-colour override; defaults to the neutral `'gray'`. */
  readonly color?: string
}

/**
 * What a device with no recognised kind is called. Core's word, not a product's
 * — it is the only device label core owns, and it is also what a surface shows
 * when no shell has installed a registry at all (`resolveDeviceTypeLabel`).
 */
export const UNKNOWN_DEVICE_LABEL = 'Unknown'

/**
 * Build the core `'unknown'` definition from an app's generic renderings. No
 * `resolve` rule — it is reached only as the fallback when no pack kind claims a
 * device. Its `vmSchema` is the generic variant, which the union composer
 * already appends terminally, so it is NOT fed back into the pack-schema union
 * (see `registry.ts`).
 */
export function createUnknownDeviceKind(
  options: UnknownDeviceKindOptions
): DeviceKindDefinition {
  const label = options.label ?? UNKNOWN_DEVICE_LABEL
  return {
    kind: UNKNOWN_DEVICE_KIND,
    featureSets: [],
    label,
    icon: options.icon ?? IconDeviceUnknown,
    // Neutral grey, matching what the hard-coded device-type badge gave the
    // Unknown case — a device with no role evidence should read as absent
    // information, not as a status.
    color: options.color ?? 'gray',
    vmSchema: options.vmSchema,
    detailTabs: options.detailTabs,
    overviewView: options.overviewView,
    listFilters: {
      typeOption: { value: UNKNOWN_DEVICE_KIND, label },
    },
    ...(options.listDetailPanel
      ? { listDetailPanel: options.listDetailPanel }
      : {}),
  }
}

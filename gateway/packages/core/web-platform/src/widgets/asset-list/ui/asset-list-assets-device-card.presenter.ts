// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Pure presenter for the Assets mobile DeviceCard.
 *
 * Keeps the card's design-rule decisions (abnormal-only footer membership,
 * online-vs-fresh tone, type-defining primary label) out of the component so
 * they're unit-testable invariants. No React, no DOM.
 */

import { resolveDeviceKindDefinition } from '../../../device-registry'
import type { DeviceCardFlag } from '../../../device-registry'
import type { NodeSummary } from '../../../shared/api'
import { deviceCardFlags } from '../../../shared/ui/device-card-flag-slots'

export interface DeviceCardFooterVm {
  readonly alarmCount: number
  readonly unacked: boolean
  /** The conditions the packs call out for this device (`WebPack.deviceCardFlags`). */
  readonly flags: readonly DeviceCardFlag[]
  /**
   * True when any abnormal condition exists — the footer renders only then.
   *
   * Sync state is deliberately not one of them. A roster row cannot
   * carry the two values that would make an unlanded write mean something, so
   * a chip there could only say "unsettled" about a property it does not name;
   * the device's own page shows what it reports and what it was asked for.
   */
  readonly show: boolean
}

export interface DeviceCardVm {
  readonly footer: DeviceCardFooterVm
  /** Coarse freshness: online → normal, offline → stale (escalates the meta line). */
  readonly freshnessTone: 'normal' | 'stale'
}

export function toDeviceCardVm(device: NodeSummary): DeviceCardVm {
  const flags = deviceCardFlags(device)
  const alarmCount = device.activeAlarmCount
  return {
    footer: {
      alarmCount,
      unacked: device.hasUnacknowledged,
      flags,
      show: alarmCount > 0 || flags.length > 0,
    },
    freshnessTone: device.online ? 'normal' : 'stale',
  }
}

/**
 * Type-defining primary metric label for the card's prominent value.
 *
 * From the resolved kind, so it always names the metric that kind's own
 * `primaryValueCell` renders, and core names no product metric.
 * `'Value'` covers both a device whose kind declares no metric and a shell
 * with no registry — neither has a metric to name.
 */
export function deviceCardPrimaryLabel(device: NodeSummary): string {
  return resolveDeviceKindDefinition(device)?.primaryValueLabel ?? 'Value'
}

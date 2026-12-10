// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Alarm-detail slot mechanism — what a pack adds to an alarm's detail
 * (`WebPack.alarmDetail`).
 *
 * The framework shows a threshold alarm generically: the channel it is on,
 * its trip and return levels, its value now. A pack whose alarm threshold
 * source gives its alarms more (a second channel, a mode, a rate limit) says
 * how they read: its cards, its rows, its wording of the sensor and of the
 * condition, and the alarm's value now and its label. The alarm detail, the
 * alarm card and the condition box ask here, and fall back to the generic
 * reading for an alarm no pack has anything to say about.
 *
 * Registration happens at app boot (`composeWebPack`), before any route can
 * render.
 */
import type { ComponentType } from 'react'
import type {
  AlarmDetailContribution,
  AlarmDetailRecord,
  AlarmDetailRow,
  DeviceKindAlarmFormat,
} from '../../device-registry/contract'

const contributionsByPack = new Map<string, AlarmDetailContribution>()

/**
 * Register one pack's contribution, or drop it when the pack has none.
 *
 * Keyed by pack id, so a pack composed twice replaces its own entry.
 */
export function registerAlarmDetail(
  packId: string,
  contribution: AlarmDetailContribution | undefined
): void {
  if (contribution) contributionsByPack.set(packId, contribution)
  else contributionsByPack.delete(packId)
}

/** The first answer a registered pack gives, packs in registration order. */
function firstAnswer<T>(
  ask: (contribution: AlarmDetailContribution) => T | undefined
): T | undefined {
  for (const contribution of contributionsByPack.values()) {
    const answer = ask(contribution)
    if (answer !== undefined) return answer
  }
  return undefined
}

/** Every registered pack's cards for an alarm's detail, in registration order. */
export function alarmDetailCards(): ReadonlyArray<
  ComponentType<{ alarm: AlarmDetailRecord }>
> {
  return [...contributionsByPack.values()].flatMap(c => c.cards ?? [])
}

/** How a pack names the alarm's sensors, or `undefined` for its sensor name. */
export function packAlarmSensorDisplay(
  alarm: AlarmDetailRecord
): string | undefined {
  return firstAnswer(c => c.sensorDisplay?.(alarm))
}

/** A pack's sentence for the alarm's condition, or `undefined` for the generic one. */
export function packAlarmDescription(
  alarm: AlarmDetailRecord,
  format: DeviceKindAlarmFormat
): string | undefined {
  return firstAnswer(c => c.describe?.(alarm, format))
}

/** The rows the packs add under the alarm's sensor. */
export function packAlarmIdentityRows(
  alarm: AlarmDetailRecord
): readonly AlarmDetailRow[] {
  return [...contributionsByPack.values()].flatMap(
    c => c.identityRows?.(alarm) ?? []
  )
}

/** The rows the packs add after the alarm's trip and return levels. */
export function packAlarmThresholdRows(
  alarm: AlarmDetailRecord,
  format: DeviceKindAlarmFormat
): readonly AlarmDetailRow[] {
  return [...contributionsByPack.values()].flatMap(
    c => c.thresholdRows?.(alarm, format) ?? []
  )
}

/** A pack's value of the alarm now, or `undefined` when no pack gives one. */
export function packAlarmLiveValue(
  alarm: AlarmDetailRecord
): number | null | undefined {
  return firstAnswer(c => c.liveValue?.(alarm))
}

/** A pack's label for the alarm's value now, or `undefined` for the generic one. */
export function packAlarmLiveValueLabel(
  alarm: AlarmDetailRecord
): string | undefined {
  return firstAnswer(c => c.liveValueLabel?.(alarm))
}

/** Whether a pack says the alarm's values are differences between two readings. */
export function packAlarmValuesAreDifferences(alarm: AlarmDetailRecord): boolean {
  return firstAnswer(c => c.valuesAreDifferences?.(alarm)) ?? false
}

/** Test seam — drops every registration. */
export function clearAlarmDetail(): void {
  contributionsByPack.clear()
}

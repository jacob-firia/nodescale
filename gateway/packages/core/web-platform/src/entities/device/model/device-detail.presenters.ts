// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device Detail Hub Presenters
 *
 * Pure ViewModel transformation functions for device-detail hub UI components,
 * kept out of ui/ so the 100% coverage rule can reach them.
 *
 * All functions: TypeScript only, zero React, zero npm packages.
 */

import type {
  DeviceDetailAlarmEntry,
  DeviceDetailSensorEntry,
} from './device-detail.types'
import { sensorChannelLabel } from '../../../shared/lib/sensor-channel-label-slots'

/** Maximum number of recent alarms shown in the side panel. */
const MAX_RECENT_ALARMS = 3

// ─── Recent Alarms Section ───────────────────────────────────────────────────

/**
 * ViewModel for the DeviceDetailRecentAlarmsSection component.
 * Derived from a list of DeviceDetailAlarmEntry (mirrors NodeAlarm).
 */
export type RecentAlarmsSectionViewModel = {
  /** True when at least one alarm is active. */
  readonly hasAlarms: boolean
  /** Count of active alarms that have NOT been acknowledged. */
  readonly unacknowledgedCount: number
  /** Count of active alarms that HAVE been acknowledged. */
  readonly acknowledgedCount: number
  /** Up to MAX_RECENT_ALARMS most-recent active alarms, sorted newest-first. */
  readonly recentAlarms: ReadonlyArray<DeviceDetailAlarmEntry>
  /** True when there are more active alarms than MAX_RECENT_ALARMS. */
  readonly hasMoreAlarms: boolean
  /** How many active alarms are not shown (activeCount - MAX_RECENT_ALARMS). */
  readonly moreAlarmCount: number
}

/**
 * Transform a flat list of alarm entries into the RecentAlarmsSection ViewModel.
 */
export function toRecentAlarmsSectionViewModel(
  alarms: ReadonlyArray<DeviceDetailAlarmEntry>
): RecentAlarmsSectionViewModel {
  const activeAlarms = alarms.filter(a => a.active)
  const unacknowledgedAlarms = activeAlarms.filter(a => !a.acknowledged)
  const acknowledgedCount = activeAlarms.length - unacknowledgedAlarms.length

  const recentAlarms = [...activeAlarms]
    .sort((a, b) => b.timestamp.valueOf() - a.timestamp.valueOf())
    .slice(0, MAX_RECENT_ALARMS)

  return {
    hasAlarms: activeAlarms.length > 0,
    unacknowledgedCount: unacknowledgedAlarms.length,
    acknowledgedCount,
    recentAlarms,
    hasMoreAlarms: activeAlarms.length > MAX_RECENT_ALARMS,
    moreAlarmCount: Math.max(0, activeAlarms.length - MAX_RECENT_ALARMS),
  }
}

// ─── Sensor Display ──────────────────────────────────────────────────────────

/**
 * Return the Mantine/CSS border color for a sensor mini-card based on alarm state.
 * Used by a kind's sensor-grid panel.
 */
export function toSensorBorderColorViewModel(
  sensor: Pick<DeviceDetailSensorEntry, 'alarming' | 'alarmState'>
): string {
  if (sensor.alarming && sensor.alarmState) {
    if (sensor.alarmState === 'active')
      return 'var(--mantine-color-thermal-critical-5)'
    if (sensor.alarmState === 'acknowledged')
      return 'var(--mantine-color-thermal-warning-5)'
    return 'var(--mantine-color-thermal-caution-5)'
  }
  return 'var(--mantine-color-default-border)'
}

/**
 * Resolve a sensor ID to its channel label (e.g., "A1", "B3"): the one in the
 * device's own sensor list, else the one a pack gives the channel
 * (`WebPack.sensorChannelLabel`), else "CH{id}".
 * Returns null when sensorId is null/undefined.
 */
export function toSensorLabelViewModel(
  sensorId: number | null | undefined,
  sensors: ReadonlyArray<Pick<DeviceDetailSensorEntry, 'id' | 'pcbLabel'>> = []
): string | null {
  if (sensorId == null) return null
  return (
    sensors.find(s => s.id === sensorId)?.pcbLabel ??
    sensorChannelLabel(sensorId) ??
    `CH${sensorId}`
  )
}

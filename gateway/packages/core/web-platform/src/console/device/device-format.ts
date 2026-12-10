// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Display formatting shared by every device surface (the roster and the device
 * page), so a device reads the same wherever it appears. Pure.
 */
import type { Tone } from '../ui/tones'

/** The fields a device's status, signal and battery are derived from. */
export interface DeviceStatusInput {
  readonly activeAlarmCount: number
  readonly hasUnacknowledged: boolean
  readonly primaryStateLabel: string
  readonly primaryStateTone: string
}

const TONE_BY_PRIMARY_STATE: Record<string, Tone> = {
  success: 'normal',
  warning: 'warning',
  error: 'critical',
  info: 'neutral',
  neutral: 'neutral',
}

/** Status precedence: alarms trump the connectivity state label. */
export function toDeviceStatus(device: DeviceStatusInput): {
  readonly label: string
  readonly tone: Tone
} {
  const alarms = device.activeAlarmCount
  if (alarms > 0) {
    return {
      label: alarms === 1 ? 'Alarm' : `Alarm ×${alarms}`,
      tone: device.hasUnacknowledged ? 'critical' : 'warning',
    }
  }
  return {
    label: device.primaryStateLabel,
    tone: TONE_BY_PRIMARY_STATE[device.primaryStateTone] ?? 'neutral',
  }
}

/** "56% (-74 dBm)"; em dash when the device has reported no signal. */
export function toSignalLabel(
  rssiPercent: number | null | undefined,
  dbm: number | null | undefined
): string {
  if (rssiPercent === null || rssiPercent === undefined) return '—'
  const percent = `${Math.round(rssiPercent)}%`
  return dbm === null || dbm === undefined
    ? percent
    : `${percent} (${Math.round(dbm)} dBm)`
}

/** "-74 dBm"; em dash when the device has reported no signal. */
export function toDbmLabel(dbm: number | null | undefined): string {
  return dbm === null || dbm === undefined ? '—' : `${Math.round(dbm)} dBm`
}

/** "83%"; em dash when the device has reported no battery. */
export function toBatteryLabel(soc: number | null | undefined): string {
  return soc === null || soc === undefined ? '—' : `${Math.round(soc)}%`
}

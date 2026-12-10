// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * View model for the parts of the device page every device has: the header
 * (name, kind, status, mesh contact) and the device summary card. Pure: the page and the
 * sensor view both render from it, so any device reads the same here as in the
 * roster.
 */

import type { GenericNodeViewModel } from '../../shared/api/generated/types.gen'
import {
  toBatteryLabel,
  toDeviceStatus,
  toSignalLabel,
} from './device-format'
import type { Tone } from '../ui/tones'

/** The fields every variant of the device union shares and this page reads. */
export type DeviceSummaryInput = Pick<
  GenericNodeViewModel,
  | 'name'
  | 'macAddress'
  | 'isOnline'
  | 'activeAlarmCount'
  | 'hasUnacknowledged'
  | 'primaryStateLabel'
  | 'primaryStateTone'
  | 'batterySoc'
  | 'rssiPercent'
  | 'meshRssi'
  | 'lastSeen'
  | 'mesh'
  | 'isDetached'
>

export interface LabeledValue {
  readonly label: string
  readonly value: string
  /** Render in a monospace face (identifiers, addresses). */
  readonly mono?: boolean
}

export interface DeviceSummaryViewModel {
  readonly name: string
  readonly deviceId: string
  /** The registered kind's label; null for a generic device. */
  readonly kindLabel: string | null
  /** The radio whose mesh the device is on, for its mesh badge; null before its first poll. */
  readonly mesh: string | null
  readonly statusLabel: string
  readonly statusTone: Tone
  /**
   * The gateway does not send the node its desired settings: the node keeps the values it
   * has, so a change made on the console does not reach it. It still reports and stays online.
   */
  readonly isDetached: boolean
  readonly rows: readonly LabeledValue[]
}

export function toDeviceSummaryViewModel(
  device: DeviceSummaryInput,
  kindLabel: string | null
): DeviceSummaryViewModel {
  const status = toDeviceStatus(device)
  return {
    name: device.name,
    deviceId: device.macAddress,
    kindLabel,
    mesh: device.mesh ?? null,
    statusLabel: status.label,
    statusTone: status.tone,
    isDetached: device.isDetached,
    rows: [
      { label: 'Connection', value: device.isOnline ? 'Online' : 'Offline' },
      {
        label: 'Signal',
        value: toSignalLabel(device.rssiPercent, device.meshRssi),
      },
      { label: 'Battery', value: toBatteryLabel(device.batterySoc) },
      {
        // The time the gateway last heard the device. The view model's
        // seconds-since field is always null and kept only for old readers.
        label: 'Last seen',
        value: device.lastSeen?.format('datetime') ?? '—',
      },
      { label: 'Device ID', value: device.macAddress, mono: true },
    ],
  }
}

export {
  toDeviceContact,
  type DeviceContactInput,
} from './device-contact'

// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device Detail Hub Test Data Builders
 *
 * Construct valid domain objects with sensible defaults for use in tests.
 * Builders are not tested themselves — they just construct data.
 */

import { Timestamp } from '../../../shared/lib/timestamp'
import type {
  DeviceDetailAlarmEntry,
  DeviceDetailSensorEntry,
} from './device-detail.types'

export function buildDeviceDetailAlarmEntry(
  overrides?: Partial<DeviceDetailAlarmEntry>
): DeviceDetailAlarmEntry {
  return {
    id: 'alarm-test-1',
    active: true,
    acknowledged: false,
    timestamp: new Timestamp('2024-01-01T00:00:00Z'),
    type: 'high_temperature',
    sensorId: 1,
    ...overrides,
  }
}

export function buildDeviceDetailSensorEntry(
  overrides?: Partial<DeviceDetailSensorEntry>
): DeviceDetailSensorEntry {
  return {
    alarming: false,
    alarmState: null,
    id: 1,
    pcbLabel: 'A1',
    ...overrides,
  }
}

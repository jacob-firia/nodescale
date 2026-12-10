// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device Detail Hub Domain Types
 *
 * Mirror types for API-generated types (NodeAlarm) and for the sensor
 * lists a kind's panel builds.
 * TypeScript's structural typing ensures the generated types are assignable
 * here at call sites without casts.
 *
 * Pattern: domain/ cannot import from @/api/generated/ — define local mirror
 * types with the same structural shape using only TypeScript primitives.
 */

import type { Timestamp } from '../../../shared/lib/timestamp'

/**
 * Alarm type string literal union — mirrors AlarmType from @/api/generated/types.gen.
 * TypeScript structural typing ensures AlarmType is assignable to AlarmTypeValue.
 * Defined locally so domain/ stays free of generated-type imports.
 */
export type AlarmTypeValue =
  | 'high_temperature'
  | 'low_battery'
  | 'offline'
  | 'sensor_failure'
  | 'safety_switch'
  | 'sensor_offline'
  | 'bus_fault'
  | 'humidity'
  | 'app_failure'
  | 'app_alarm'

/**
 * Subset of NodeAlarm used by device-detail hub domain layer.
 * NodeAlarm (generated) is structurally assignable to this type.
 */
export type DeviceDetailAlarmEntry = {
  readonly id: string
  readonly active: boolean
  readonly acknowledged: boolean
  readonly timestamp: Timestamp
  readonly type: AlarmTypeValue
  readonly sensorId: number | null | undefined
}

/**
 * One entry of the sensor list a kind's panel builds for its device, as the
 * device-detail hub reads it: a pack's own sensor type is structurally
 * assignable to this one, so the hub needs no import of the pack.
 */
export type DeviceDetailSensorEntry = {
  readonly alarming: boolean
  readonly alarmState?: string | null
  readonly id: number
  readonly pcbLabel: string
}

/**
 * An indicator lamp's states, where a product's devices report one (the core
 * serves none).
 */
export type LampStatus = 'R' | 'Y' | 'G' | 'Off' | null

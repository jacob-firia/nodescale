// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * An alarm list's rows in their device kind's words.
 *
 * The alarm record carries the data model's label for an alarm ("Temperature
 * above temp_high threshold") and, for most kinds, no sensor or current value.
 * The device's view model holds what the label leaves out: the threshold, the
 * reading, its value now. A kind that knows how to put those together says so
 * through its `alarmWording`; this applies what it says to each row.
 */

import type { AlarmDetail as Alarm } from '../../../shared/api/generated/types.gen'
import type { KindWordedAlarm } from '../../../entities/alarm'
import type {
  DeviceKindAlarmFormat,
  DeviceKindDefinition,
} from '../../../device-registry/contract'

/** The two fields of a device view model this reads. */
interface DeviceSummary {
  readonly kind: string
  readonly id: string
}

/**
 * Each alarm with its kind's wording applied, or the same alarm when its
 * device is unknown, its kind has no wording, or the kind says nothing about
 * it. Returns the input array itself when no row changes, so a memo built on
 * it holds.
 */
export function withKindAlarmWording(
  alarms: Alarm[],
  devices: readonly DeviceSummary[] | undefined,
  kindOf: (kind: string) => DeviceKindDefinition | undefined,
  format: DeviceKindAlarmFormat
): KindWordedAlarm[] {
  if (!devices || devices.length === 0) return alarms
  const byId = new Map(devices.map(d => [d.id, d]))
  let changed = false
  const out = alarms.map(alarm => {
    const device = byId.get(alarm.nodeId)
    const wording = device
      ? kindOf(device.kind)?.alarmWording?.(alarm, device, format)
      : undefined
    if (!wording) return alarm
    changed = true
    return {
      ...alarm,
      ...(wording.message !== undefined && {
        message: wording.message,
        messageFromKind: true,
      }),
      ...(wording.sensorName !== undefined && {
        sensorName: wording.sensorName,
      }),
      // The kind's reading, in the unit it names, else in the unit of the
      // record's threshold.
      ...(wording.currentValue !== undefined && {
        liveValue: wording.currentValue,
        ...(wording.unit !== undefined && { liveValueUnit: wording.unit }),
      }),
      // The record's own threshold, when it has one, is what tripped. The
      // kind's is in the unit the kind names, or in none.
      ...(wording.thresholdValue !== undefined &&
        alarm.threshold == null && {
          threshold: wording.thresholdValue,
          thresholdUnit: wording.unit ?? null,
        }),
      ...(wording.typeColor !== undefined && { typeColor: wording.typeColor }),
    }
  })
  return changed ? out : alarms
}

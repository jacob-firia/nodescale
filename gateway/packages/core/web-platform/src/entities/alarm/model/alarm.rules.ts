// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Alarm Utility Functions
 *
 * Pure functions for alarm display logic.
 */

import type {
  AlarmDetail as Alarm,
  AlarmCausality,
  AlarmType,
} from '../../../shared/api/generated/types.gen'
import type { DeviceKindAlarmFormat } from '../../../device-registry/contract'
import { registeredAlarmType } from '../../../shared/ui/alarm-type-slots'
import { isTemperatureUnit } from '../../../shared/lib/temperature.utils'
import {
  packAlarmDescription,
  packAlarmLiveValue,
  packAlarmLiveValueLabel,
  packAlarmValuesAreDifferences,
  packAlarmSensorDisplay,
} from '../../../shared/ui/alarm-detail-slots'

/**
 * An alarm record as its device kind words it: the record itself, plus the
 * colour of its type pill when the kind gives one. A kind tiers its own
 * alarms, so the same type can be a warning on one kind and critical on
 * another; the pill follows the kind's tier.
 */
export type KindWordedAlarm = Alarm & {
  /** A theme colour name for the type pill, overriding the type's own. */
  readonly typeColor?: string
  /** True when the message is the kind's own sentence, not the record's label. */
  readonly messageFromKind?: boolean
  /**
   * The alarm's value now, as its kind reads it off the device (`null` when
   * the kind knows there is none). Left out, a pack's
   * `alarmDetail.liveValue` gives it, if any pack does.
   */
  readonly liveValue?: number | null
  /**
   * The unit of `liveValue`, when its kind names one; left out, the value is
   * in the unit of the alarm's threshold (`thresholdUnit`).
   */
  readonly liveValueUnit?: string | null
}

export type CausalityIconName =
  | 'fire'
  | 'bolt'
  | 'arrows'
  | 'toggle'
  | 'warning'
  | 'question'
export type AcknowledgeButtonState =
  | 'acknowledge'
  | 'awaiting-rtn'
  | 'acknowledged'

/**
 * Get the icon name for the alarm causality type
 */
export function getCausalityIcon(
  causality: AlarmCausality | null | undefined
): CausalityIconName {
  switch (causality) {
    case 'threshold':
      return 'fire'
    case 'rate':
      return 'bolt'
    case 'both':
      return 'fire' // Default to fire for "both" since threshold is primary
    case 'binary':
      return 'toggle'
    case 'sensor_error':
      return 'warning'
    case 'unknown':
      return 'question'
    default:
      return 'question'
  }
}

/**
 * The alarm's sensor as the detail names it: a pack's reading of the
 * alarm's sensors when one gives it (`WebPack.alarmDetail.sensorDisplay`),
 * else the sensor's name.
 */
export function formatSensorDisplay(alarm: Alarm): string {
  if (!alarm.sensorName) {
    return '-'
  }
  return packAlarmSensorDisplay(alarm) ?? alarm.sensorName
}

/**
 * The alarm's value now: its kind's reading when the kind gives one, else a
 * pack's (`WebPack.alarmDetail.liveValue`), else none.
 */
export function alarmLiveValue(alarm: KindWordedAlarm): number | null {
  if (alarm.liveValue !== undefined) return alarm.liveValue
  return packAlarmLiveValue(alarm) ?? null
}

/**
 * The unit of the alarm's value now: the one its kind names with its
 * reading, else the unit of the alarm's threshold, else none.
 */
export function alarmLiveValueUnit(alarm: KindWordedAlarm): string | null {
  if (alarm.liveValue !== undefined && alarm.liveValueUnit !== undefined)
    return alarm.liveValueUnit
  return alarm.thresholdUnit ?? null
}

/** The generic label of the alarm's value now in its detail. */
export const LIVE_VALUE_LABEL = 'Current Value'

/**
 * The label of the alarm's value now in its detail: a pack's
 * (`WebPack.alarmDetail.liveValueLabel`), else the generic one.
 */
export function alarmLiveValueLabel(alarm: Alarm): string {
  return packAlarmLiveValueLabel(alarm) ?? LIVE_VALUE_LABEL
}

interface TempFormatter {
  display: (celsius: number | null | undefined) => string
  displayDelta: (celsiusDelta: number | null | undefined) => string
}

/**
 * A value of the alarm's threshold's measurement (its threshold, its return
 * level, its trip value) in the unit the gateway serves with the threshold
 * (`thresholdUnit`): a temperature in the site's temperature unit, any other
 * unit as served ("65.0 %RH"), and a value with no unit as a bare number.
 */
export function formatThresholdValue(
  value: number,
  unit: string | null | undefined,
  tempFormatter: TempFormatter
): string {
  if (isTemperatureUnit(unit)) return tempFormatter.display(value)
  const text = value.toFixed(1)
  return unit ? `${text} ${unit}` : text
}

/**
 * A difference between two values of the threshold's measurement (a rate's
 * change per minute, a differential rule's gap): a temperature difference in
 * the site's temperature unit with no offset (2.0 °C is 3.6 °F), any other
 * unit as served, and a difference with no unit as a bare number.
 */
export function formatThresholdDifference(
  value: number,
  unit: string | null | undefined,
  tempFormatter: TempFormatter
): string {
  if (isTemperatureUnit(unit)) return tempFormatter.displayDelta(value)
  const text = value.toFixed(1)
  return unit ? `${text} ${unit}` : text
}

/**
 * The formatters a kind's or a pack's alarm wording is given, bound to the
 * site's temperature unit.
 */
export function alarmValueFormat(
  tempFormatter: TempFormatter
): DeviceKindAlarmFormat {
  return {
    value: (value, unit) => formatThresholdValue(value, unit, tempFormatter),
    difference: (value, unit) =>
      formatThresholdDifference(value, unit, tempFormatter),
  }
}

/**
 * The alarm's value now in its unit (`alarmLiveValueUnit`), or a dash when
 * there is none.
 */
export function formatAlarmLiveValue(
  alarm: KindWordedAlarm,
  tempFormatter: TempFormatter
): string {
  const value = alarmLiveValue(alarm)
  if (value === null) return '-'
  return formatAlarmValue(alarm, value, alarmLiveValueUnit(alarm), tempFormatter)
}

/**
 * One of the alarm's values (threshold, return level, trip value, value now)
 * in `unit`: as a difference when a pack says the alarm's values are
 * differences between two readings (`WebPack.alarmDetail.valuesAreDifferences`),
 * else as a reading.
 */
export function formatAlarmValue(
  alarm: Alarm,
  value: number,
  unit: string | null | undefined,
  tempFormatter: TempFormatter
): string {
  return packAlarmValuesAreDifferences(alarm)
    ? formatThresholdDifference(value, unit, tempFormatter)
    : formatThresholdValue(value, unit, tempFormatter)
}

/**
 * Generate a human-readable description of the alarm condition
 */
export function generateAlarmDescription(
  alarm: Alarm,
  tempFormatter: TempFormatter
): string {
  const sensorDisplay = formatSensorDisplay(alarm)

  // Sensor error alarm
  if (alarm.causality === 'sensor_error' || alarm.hasSensorError) {
    const errorCount = alarm.sensorErrors.length
    if (errorCount > 0) {
      return `Sensor error detected on ${errorCount} channel${errorCount > 1 ? 's' : ''}`
    }
    return 'Sensor error detected'
  }

  // A pack's sentence for an alarm its threshold source words itself
  const packDescription = packAlarmDescription(
    alarm,
    alarmValueFormat(tempFormatter)
  )
  if (packDescription !== undefined) return packDescription

  // Threshold-based alarm, in the threshold's unit
  if (alarm.threshold !== null) {
    const unit = alarm.thresholdUnit
    const tripValue =
      alarm.tripValue !== null
        ? formatAlarmValue(alarm, alarm.tripValue, unit, tempFormatter)
        : 'threshold'
    return `${sensorDisplay} reached ${tripValue} (threshold: ${formatAlarmValue(alarm, alarm.threshold, unit, tempFormatter)})`
  }

  // Fallback to message
  return alarm.message
}

/**
 * Determine the state of the acknowledge button
 *
 * Backend only allows acknowledging alarms AFTER they return to normal (RTN).
 * - Active alarms (still in alarm condition) cannot be acknowledged yet
 * - Only RTN'd alarms (active: false) can be acknowledged
 */
export function getAcknowledgeButtonState(
  alarm: Alarm
): AcknowledgeButtonState {
  if (alarm.acknowledged) {
    return 'acknowledged'
  }
  // Not acknowledged - check if alarm has returned to normal
  if (alarm.active) {
    // Alarm is still active (hasn't RTN) - can't acknowledge yet
    return 'awaiting-rtn'
  }
  // Alarm has RTN and is not acknowledged - ready to acknowledge
  return 'acknowledge'
}

/**
 * Find the next acknowledgeable alarm after the current one.
 *
 * Scans forward from the current alarm's position, then wraps around.
 * Only returns alarms in 'acknowledge' state (RTN'd and not yet acknowledged).
 * Returns null if no candidate exists.
 */
export function findNextAcknowledgeable(
  currentId: string,
  alarms: Alarm[]
): string | null {
  const currentIndex = alarms.findIndex(a => a.id === currentId)
  if (currentIndex === -1) return null

  const len = alarms.length

  // Scan forward from current+1, wrapping around, excluding current
  for (let i = 1; i < len; i++) {
    const candidate = alarms[(currentIndex + i) % len]!
    if (getAcknowledgeButtonState(candidate) === 'acknowledge') {
      return candidate.id
    }
  }

  return null
}

/**
 * Recovery semantics for an alarm type, for the "what clears it" hint
 * (ISA-18.2): terminal faults need a physical fix; self-clearing
 * faults auto-recover when the condition resolves — so operators don't dispatch
 * a tech for something that clears itself. Returns null when unclassified.
 * The sets below are the framework's own types; a pack classifies its own.
 */
export type AlarmRecovery = 'service' | 'self-clearing'

const SERVICE_TYPES: ReadonlySet<string> = new Set([
  'bus_fault',
  'sensor_failure',
])
const SELF_CLEARING_TYPES: ReadonlySet<string> = new Set([
  'high_temperature',
  'low_battery',
  'offline',
  'sensor_offline',
  'safety_switch',
  'app_failure',
])

export function alarmRecovery(
  type: AlarmType | (string & {})
): AlarmRecovery | null {
  if (SERVICE_TYPES.has(type)) return 'service'
  if (SELF_CLEARING_TYPES.has(type)) return 'self-clearing'
  // A pack's own type, as the pack describes it (`WebPack.alarmTypes`).
  return registeredAlarmType(type)?.recovery ?? null
}

/**
 * Which secondary metric the mobile card shows in its middle slot.
 * Pure selection (the card formats the value): RTN time > trip count >
 * active duration > acknowledged time.
 */
export type AlarmMiddleMetric = 'rtn' | 'trips' | 'duration' | 'ack'

export function alarmMiddleMetric(alarm: Alarm): AlarmMiddleMetric {
  if (alarm.rtnAt) return 'rtn'
  if (alarm.occurrenceCount > 1) return 'trips'
  if (alarm.duration !== null && alarm.active) return 'duration'
  if (alarm.acknowledgedAt) return 'ack'
  return 'rtn'
}

/**
 * How long the alarm lasted, in seconds. The gateway sends a duration only
 * while the alarm is active; a returned alarm lasted from its start to its
 * return to normal.
 */
export function alarmDurationSeconds(alarm: Alarm): number | null {
  if (alarm.duration !== null && alarm.duration !== undefined)
    return alarm.duration
  if (!alarm.rtnAt || !alarm.timestamp) return null
  return Math.max(
    0,
    Math.round((alarm.rtnAt.valueOf() - alarm.timestamp.valueOf()) / 1000)
  )
}

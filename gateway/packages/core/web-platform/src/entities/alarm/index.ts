// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * entities/alarm — public API
 */

// lib
export { resolveAlarmState } from './lib/resolve-alarm-state'
export type { AlarmState, AlarmStateInput } from './lib/resolve-alarm-state'

// model
export {
  getCausalityIcon,
  formatSensorDisplay,
  generateAlarmDescription,
  getAcknowledgeButtonState,
  findNextAcknowledgeable,
} from './model/alarm.rules'
export type {
  KindWordedAlarm,
  CausalityIconName,
  AcknowledgeButtonState,
} from './model/alarm.rules'
// api
export { alarmKeys } from './api/alarm.keys'
export { useAlarmList } from './api/alarm.queries'
export { useAlarmCounts } from './api/alarm-counts.queries'

// ui
export { AlarmStateBadge } from './ui/alarm-state-badge'
export { AlarmTypeBadge } from './ui/alarm-type-badge'
export { AlarmConditionBox } from './ui/alarm-condition-box'
export { AlarmMobileCard } from './ui/alarm-mobile-card'
export { AlarmCausalityIcon } from './ui/alarm-causality-icon'
export { AlarmTimelineSection } from './ui/alarm-timeline-section'
export { AlarmDetailContent } from './ui/alarm-detail-content'
export { AlarmSensorErrorCard } from './ui/alarm-sensor-error-card'

// Every module in this group, so the barrel is the group's whole surface.
// The curated exports above name the primary API and say what it is for; these
// complete it. A named re-export is not enough on its own — `export { useX }
// from './use-x'` publishes one binding and leaves that module's types and
// siblings unreachable — and a consumer reaches this group only through this
// subpath, so a symbol the barrel omits is a symbol the package does not have.
export * from './api/alarm-counts.queries'
export * from './api/alarm.keys'
export * from './api/alarm.queries'
export * from './lib/resolve-alarm-state'
export * from './model/alarm.rules'
export * from './ui/alarm-causality-icon'
export * from './ui/alarm-condition-box'
export * from './ui/alarm-detail-content'
export * from './ui/alarm-mobile-card'
export * from './ui/alarm-sensor-error-card'
export * from './ui/alarm-state-badge'
export * from './ui/alarm-timeline-section'
export * from './ui/alarm-type-badge'

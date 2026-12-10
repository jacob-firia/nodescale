// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * entities/device — public API
 */

// model
export type { DeviceContext } from './model/device-context.types'
export {
  getBatteryColor,
  getEffectiveBatterySoc,
  rssiToPercent,
  formatRssiWithPercent,
  getPercentBars,
  getPercentColorClass,
  getPercentQuality,
} from './model/device.rules'
export {
  getSeverityColor,
  BATTERY_TIERS,
  SYSTEM_HEALTH_TIERS,
  PROXIMITY_TIERS,
} from './model/severity-colors.constants'
export type { SeverityTier } from './model/severity-colors.constants'

export { toLampStatus, toMeshSuccessRate } from './model/device-detail.rules'
export {
  toRecentAlarmsSectionViewModel,
  toSensorBorderColorViewModel,
  toSensorLabelViewModel,
  type RecentAlarmsSectionViewModel,
} from './model/device-detail.presenters'
export type {
  AlarmTypeValue,
  DeviceDetailAlarmEntry,
  DeviceDetailSensorEntry,
  LampStatus,
} from './model/device-detail.types'
export {
  buildDeviceDetailAlarmEntry,
  buildDeviceDetailSensorEntry,
} from './model/device-detail.builders'

// api
export { deviceKeys } from './api/device.keys'
export {
  useDeviceViewModels,
  deviceViewModelsQueryOptions,
  selectDeviceById,
  DEVICE_VIEW_MODEL_POLLING_INTERVAL,
  type DeviceViewModelUnion,
} from './api/use-device-view-models'

// ui
// Generic device-detail cards. None names a device kind, so an app's generic
// tabs and a pack's own tabs both read them from here.
export { DeviceInfoCard } from './ui/device-info-card'
export { MeshStatsCard } from './ui/device-mesh-stats-card'
export { AlarmSummaryCard } from './ui/device-alarm-summary-card'
export { DeviceDetailFirmwareSection } from './ui/device-detail/firmware-section'
export { DeviceDetailHealthSection } from './ui/device-detail/health-section'
export { DeviceDetailIdentitySection } from './ui/device-detail/identity-section'
export { DeviceDetailMetricRow } from './ui/device-detail/metric-row'
export { DeviceDetailRecentAlarmsSection } from './ui/device-detail/recent-alarms-section'
export { DeviceDetailNodeAlarmRow } from './ui/device-detail/node-alarm-row'

// Every module in this group, so the barrel is the group's whole surface.
// The curated exports above name the primary API and say what it is for; these
// complete it. A named re-export is not enough on its own — `export { useX }
// from './use-x'` publishes one binding and leaves that module's types and
// siblings unreachable — and a consumer reaches this group only through this
// subpath, so a symbol the barrel omits is a symbol the package does not have.
export * from './api/device.keys'
export * from './api/use-device-view-models'
export * from './model/device-context.types'
export * from './model/device-detail.builders'
export * from './model/device-detail.presenters'
export * from './model/device-detail.rules'
export * from './model/device-detail.types'
export * from './model/device-quality'
export * from './model/device.rules'
export * from './model/severity-colors.constants'
export * from './ui/device-alarm-summary-card'
export * from './ui/device-detail/firmware-section'
export * from './ui/device-detail/health-section'
export * from './ui/device-detail/identity-section'
export * from './ui/device-detail/metric-row'
export * from './ui/device-detail/recent-alarms-section'
export * from './ui/device-detail/node-alarm-row'
export * from './ui/device-freshness-indicator'
export * from './ui/device-info-card'
export * from './ui/device-mesh-stats-card'

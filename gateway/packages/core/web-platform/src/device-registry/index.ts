// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * device-registry — the core web-platform device-kind contract + registry.
 * Provisional and additive-only; no stability guarantee until proven across
 * several packs.
 *
 * This is the generic seam every app shell consumes: a product shell registers
 * its packs against it; packs/demo/web registers no packs and still
 * resolves `'unknown'` and validates every device via the terminal generic VM
 * variant. The package names no product kind and imports
 * nothing from an app — the app-shaped values enter behind the contract seams.
 */
export type {
  DeviceKind,
  DeviceKindDefinition,
  DeviceKindResolve,
  DeviceKindListFilters,
  DeviceKindTypeOption,
  DeviceKindPrimaryValueCellProps,
  DeviceKindAlarm,
  DeviceKindAlarmFormat,
  DeviceKindAlarmWording,
  DeviceKindDetailPanelProps,
  DeviceKindSummarySectionProps,
  DeviceKindMarkerShape,
  DeviceKindMapMarker,
  DeviceKindListStateBadgeProps,
  DeviceKindCommissioningFlow,
  DeviceCapabilityOverlay,
  DeviceRoleFlags,
  DeviceRoleEvidence,
  DeviceDetailRecord,
  NavContext,
  NavRadio,
  NavSection,
  NavSectionItem,
  SettingsSection,
  SettingsSectionIcon,
  DashboardTile,
  AlarmTypeIcon,
  AlarmTypePresentation,
  AlarmDetailContribution,
  AlarmDetailRecord,
  AlarmDetailRow,
  DeviceCardFlag,
  DeviceCardRecord,
  AssetTagTypePresentation,
  WebPack,
} from './contract'
export { UNKNOWN_DEVICE_KIND } from './contract'

export { createWebRegistry, type WebRegistry } from './registry'

export {
  installActiveDeviceRegistry,
  resetActiveDeviceRegistry,
  resolveDeviceKindDefinition,
  resolveDeviceTypeLabel,
  activeDeviceKind,
  activeDeviceKinds,
  activeDeviceViewModelUnion,
  type ActiveDeviceRegistry,
} from './active'

export {
  resolveDeviceKind,
  resolveDetailTabs,
  resolveOverviewView,
  resolveDeviceBadge,
  roleFlagsOf,
  widestDetailTabs,
  type DeviceBadge,
} from './resolve'

export { deviceViewModelUnion, type DeviceViewModelUnion } from './vm-union'

export {
  createUnknownDeviceKind,
  UNKNOWN_DEVICE_LABEL,
  type UnknownDeviceKindOptions,
} from './unknown-kind'

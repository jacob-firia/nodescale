// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The gateway console every product's web app can share: the shell around
 * the signed-in pages (rail, header band, side panel, account menu), the
 * sign-in screens and the session behind them, and the console's pages (the
 * dashboard, the Site List and Site Map, the device page, firmware, alarms,
 * settings, Users and Connect an Agent) with their rail. An app gives it a
 * brand, its rail and any pages of its own (`buildConsoleRoutes`), and wraps
 * its router in `ConsoleProviders`. A pack adds to its pages through the
 * `WebPack` contract; a device kind's own view draws with the device page's
 * parts below.
 */
export type { ConsoleBrand, ConsoleConfig, ConsoleNavItem } from './console-config'
export { buildConsoleRoutes, type ConsolePages } from './console-routes'
export { consoleNav } from './console-nav'
export { ConsoleProviders } from './shell/console-providers'
export { ColorSchemeMenu } from './shell/color-scheme-menu'
export { RequireSession } from './session/require-session'
export { LoginPage } from './sign-in/login-page'
export { useCurrentUser } from './session/session'

// The device page's parts, for a device kind's overview view.
export {
  isNotFoundError,
  useDeviceViewModel,
  devicePollOptions,
  type ConsoleDevice,
} from './device/device-detail.queries'
export {
  toDeviceSummaryViewModel,
  type DeviceSummaryViewModel,
  type LabeledValue,
} from './device/device-detail.vm'
export { DeviceSummaryCard } from './device/DeviceCards'
export { DetailSection, LabeledRows } from './device/DetailSection'
export { ToneBadge } from './ui/ToneBadge'
export { TONE_COLOR, type Tone } from './ui/tones'

// The console's status parts, as the design system shows them.
export { KpiStat } from './dashboard/tiles/KpiStat'
export type { KpiVm } from './dashboard/tiles/fleet-kpis.vm'
export { SetupChip, SetupStrip, TodoRow, TodoTag } from './device/setup-status'

// The device page's tabs, for an app's end-to-end tests against a gateway.
export { SettingsTab } from './device/settings-tab/SettingsTab'
export { SettingsLeft } from './device/settings-tab/SettingsLeft'
export { PropertiesContainer } from './device/properties/properties.container'

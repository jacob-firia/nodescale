// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Device page routes. The page is tabbed, and each tab has its own path so a
 * tab can be linked to, reloaded and stepped back from:
 *
 *   /devices/:id              Overview
 *   /devices/:id/settings     Settings
 *   /devices/:id/properties   Properties
 *   /devices/:id/terminal     Terminal
 *
 * Settings is the one home of every setting an operator edits (the name, the
 * node's settings, its alarm thresholds, whether it is in service), in every
 * build. Properties (the raw feature-set table, editable) and Terminal (the
 * node's command line) are developer surfaces: a production build shows
 * neither tab and treats their paths as tabs that do not exist, the same
 * `isDevBuild` rule every product's gateway app applies.
 */

import { isDevBuild } from '../../shared/config'

/** The device page's tabs, in the order they are shown. */
export const DEVICE_TABS = [
  'overview',
  'settings',
  'properties',
  'terminal',
] as const

export type DeviceTab = (typeof DEVICE_TABS)[number]

/** The tabs only a dev build offers. */
const DEVELOPER_DEVICE_TABS: ReadonlySet<DeviceTab> = new Set([
  'properties',
  'terminal',
])

/** The tabs this build shows, in order. */
export function visibleDeviceTabs(isDev: boolean = isDevBuild): DeviceTab[] {
  return DEVICE_TABS.filter(t => isDev || !DEVELOPER_DEVICE_TABS.has(t))
}

/** Each tab's label in the tab bar. */
export const DEVICE_TAB_LABELS: Record<DeviceTab, string> = {
  overview: 'Overview',
  settings: 'Settings',
  properties: 'Properties',
  terminal: 'Terminal',
}

/**
 * The tab a route's `:tab` segment names. No segment is the overview; a
 * segment that names no tab is null, so the page can say so rather than
 * quietly showing a different tab than the address asked for.
 */
export function toDeviceTab(
  segment: string | undefined,
  isDev: boolean = isDevBuild
): DeviceTab | null {
  if (segment === undefined || segment === '') return 'overview'
  if (segment === 'overview') return null
  return (visibleDeviceTabs(isDev) as readonly string[]).includes(segment)
    ? (segment as DeviceTab)
    : null
}

/** The device detail route for a device id (the view model's `id`). */
export function deviceDetailPath(id: string): string {
  return `/devices/${encodeURIComponent(id)}`
}

/** The route of one tab of a device's page; the overview is the bare page. */
export function deviceTabPath(id: string, tab: DeviceTab): string {
  const base = deviceDetailPath(id)
  return tab === 'overview' ? base : `${base}/${tab}`
}

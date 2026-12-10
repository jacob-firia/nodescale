// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * This console's device page paths, for the platform's shared links (a
 * device's name in the alarm list, an alarm's "view device"): the page is
 * /devices/:id, and its tabs are this console's own. A link to a tab this
 * build does not show (a developer tab, in a production build) opens the
 * page itself, never a tab that would say it does not exist.
 */
import type { DevicePaths } from '../../shared/lib/device-path'
import {
  deviceDetailPath,
  deviceTabPath,
  visibleDeviceTabs,
  type DeviceTab,
} from './device-routes'

function isVisibleDeviceTab(tab: string): tab is DeviceTab {
  return (visibleDeviceTabs() as readonly string[]).includes(tab)
}

export const consoleDevicePaths: DevicePaths = {
  base: '/devices',
  page: (id, tab) =>
    tab !== undefined && isVisibleDeviceTab(tab)
      ? deviceTabPath(id, tab)
      : deviceDetailPath(id),
}

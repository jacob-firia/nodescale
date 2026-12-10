// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The device log: a node's own WARNING-and-above records, as the gateway reads
 * them from the node's ring. Product-neutral: every app mounts `DeviceLogCard`
 * on its device page inside its `DeviceLogApiProvider` (an app on the platform
 * client supplies `platformDeviceLogApi` from `./platform-api`; an app with its
 * own client supplies its own).
 */

export { DeviceLogCard } from './ui/device-log-card'
export {
  DeviceLogApiProvider,
  useDeviceLogApi,
  type DeviceLogApi,
} from './api/device-log-api'

// Every module in this group, so the barrel is the group's whole surface.
export * from './api/device-log.keys'
export * from './api/device-log.queries'
export * from './model/device-log.view'
export * from './ui/device-log-card'

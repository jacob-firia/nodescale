// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The console's dashboard tiles: generic, no-pack monitoring surfaces.
 *
 * Every tile reads a generic core API surface (no pack entity, no new backend)
 * and renders through a shared VM → presentational → container split. The page
 * composes these container components into its tiers.
 */

export {
  AlarmsKpi,
  DevicesOnlineKpi,
  TagsPresentKpi,
  ActiveRolloutsKpi,
} from './fleet-kpis.container'
export { GatewayInfoCardContainer } from './gateway-info.container'
export { SystemHealthCardContainer } from './system-health.container'
export { NetworkStatusCardContainer } from './network-status.container'
export { TagPresenceCardContainer } from './tag-presence.container'
export { FirmwareRolloutCardContainer } from './firmware-rollout.container'
export { GatewayMapSummary } from './GatewayMapSummary'

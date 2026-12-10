// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

export { SiteMapPageContainer } from './ui/site-map-viewer-site-map-page-container'

// Embed-the-map primitives — used by the Asset Tags Overview's Tier-2
// preview tile so that surface renders the SAME tile background and
// SAME node / asset-tag chip icons as the live `/site-map` page,
// rather than a divergent SVG schematic.
export { MapContainer as SiteMapContainer } from './ui/site-map-viewer-site-map-container'
export { MapErrorBoundary as SiteMapErrorBoundary } from './ui/site-map-viewer-site-map-error-boundary'
export { useSiteMapPreviewSetup } from './api/site-map-preview.setup'
export type { NodeSummaryDomainEntry } from '../../entities/node/model/node-summary.types'

// Every module in this group, so the barrel is the group's whole surface.
// The curated exports above name the primary API and say what it is for; these
// complete it. A named re-export is not enough on its own — `export { useX }
// from './use-x'` publishes one binding and leaves that module's types and
// siblings unreachable — and a consumer reaches this group only through this
// subpath, so a symbol the barrel omits is a symbol the package does not have.
export * from './api/overlay.schema'
export * from './api/site-map-gateway.queries'
export * from './api/site-map-page.queries'
export * from './api/site-map-panels.store'
export * from './api/site-map-preview.setup'
export * from './api/site-map.mutations'
export * from './api/site-map.overlay.queries'
export * from './api/site-map.queries'
export * from './api/site-map.store'
export * from './api/site-map.topology.queries'
export * from './lib/single-anchor-tag-fanout'
export * from './model/overlay-placement.rules'
export * from './model/site-map.builders'
export * from './model/site-map.constants'
export * from './model/site-map.presenters'
export * from './model/site-map.topology.rules'
export * from './model/site-map.topology.types'
export * from './model/site-map.types'
export * from './model/node-icons.rules'
export * from './ui/site-map-status-labels.context'
export * from './ui/asset-tag-chip-icons'
export * from './ui/site-map-viewer-site-map-asset-tag-markers'
export * from './ui/site-map-viewer-site-map-asset-tag-markers.vm'
export * from './ui/site-map-viewer-site-map-container'
export * from './ui/site-map-viewer-site-map-controls'
export * from './ui/site-map-viewer-site-map-device-panel-health-section'
export * from './ui/site-map-viewer-site-map-device-panel'
export * from './ui/site-map-viewer-site-map-gateway-panel'
export * from './ui/site-map-viewer-site-map-error-boundary'
export * from './ui/site-map-viewer-site-map-events-handler'
export * from './ui/site-map-viewer-site-map-filter-config'
export * from './ui/site-map-viewer-site-map-filter-panel'
export * from './ui/site-map-viewer-site-map-gateway-marker'
export * from './ui/site-map-viewer-site-map-icon-factory'
export * from './ui/site-map-viewer-site-map-legend'
export * from './ui/site-map-viewer-site-map-location-not-set'
export * from './ui/site-map-viewer-site-map-mesh-overlay'
export * from './ui/site-map-viewer-site-map-overlay-image'
export * from './ui/site-map-viewer-site-map-overlay-panel'
export * from './ui/site-map-viewer-site-map-overlay-positioning'
export * from './ui/site-map-viewer-site-map-page-container'
export * from './ui/site-map-viewer-site-map-repositioning-bar'
export * from './ui/site-map-viewer-site-map-skeleton'
export * from './ui/site-map-viewer-site-map-tile-layers'
export * from './ui/site-map-viewer-site-map-use-map-theme'
export * from './ui/site-map-viewer-site-map-use-site-map-state'
export * from './ui/site-map-viewer-site-map-node-marker'
export * from './ui/site-map-viewer-site-map-node-markers'

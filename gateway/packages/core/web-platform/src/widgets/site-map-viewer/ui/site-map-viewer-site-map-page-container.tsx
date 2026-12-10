// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * SiteMapPageContainer
 *
 * Container component for the site map page. Owns all data fetching,
 * store interactions, and side effects. Renders the map and control panels.
 */

import { useMemo } from 'react'
import { Group, Box } from '@mantine/core'
import { useSiteMapPageData } from '../api/site-map-page.queries'
import type { SiteMapOpening } from '../api/site-map-gateway.queries'
import { MapContainer } from './site-map-viewer-site-map-container'
import { MapControls } from './site-map-viewer-site-map-controls'
import { RepositioningBar } from './site-map-viewer-site-map-repositioning-bar'
import { OverlayPositioningBar } from './site-map-viewer-site-map-overlay-positioning'
import { MapErrorBoundary } from './site-map-viewer-site-map-error-boundary'
import {
  DevicePanelContent,
  type SiteMapDeviceLink,
} from './site-map-viewer-site-map-device-panel'
import { GatewayPanelContent } from './site-map-viewer-site-map-gateway-panel'
import { SiteMapStatusLegend } from './site-map-viewer-site-map-status-legend'
import { SiteMapLocationNotSet } from './site-map-viewer-site-map-location-not-set'
import { SiteMapStatusLabelsContext } from './site-map-status-labels.context'
import type { MarkerStatusLabels } from '../model/site-map.presenters'

const PANELS = {
  DevicePanelContent,
  GatewayPanelContent: () => <GatewayPanelContent />,
}

export interface SiteMapPageContainerProps {
  /**
   * Where the device panel's "Go to Device" leads, for an app whose device
   * page is not the default `devicePath`. Pass a stable (module-level) object: the panel is
   * rebuilt when it changes.
   */
  readonly deviceLink?: SiteMapDeviceLink
  /**
   * The app's own view of the gateway, at the head of the gateway's panel
   * (which otherwise names the site). Pass a stable (module-level) component.
   */
  readonly gatewaySummary?: React.ComponentType
  /**
   * Where the map opens at a located site: `'gateway'` (the default) on the
   * gateway at its zoom, `'fleet'` framed to the gateway and every device,
   * clear of the map's controls.
   */
  readonly openOn?: SiteMapOpening
  /**
   * The product's own words for some statuses, used by the legend and by each
   * marker's hover label and accessible name. Off by default: every status
   * keeps its default word.
   */
  readonly statusLabels?: MarkerStatusLabels
}

const NO_STATUS_LABELS: MarkerStatusLabels = {}

export function SiteMapPageContainer({
  deviceLink,
  gatewaySummary,
  openOn,
  statusLabels = NO_STATUS_LABELS,
}: SiteMapPageContainerProps = {}): React.ReactElement {
  const panels = useMemo(
    () => ({
      DevicePanelContent: deviceLink
        ? ({
            node,
          }: {
            node: Parameters<typeof DevicePanelContent>[0]['node']
          }) => (
            <DevicePanelContent node={node} deviceLink={deviceLink} />
          )
        : PANELS.DevicePanelContent,
      GatewayPanelContent: gatewaySummary
        ? () => <GatewayPanelContent summary={gatewaySummary} />
        : PANELS.GatewayPanelContent,
    }),
    [deviceLink, gatewaySummary]
  )
  const {
    filteredNodes,
    repositioningBar,
    hasExternalPanelOpen,
    isPositioningMode,
    handleNodeClick,
    fleetFrame,
    statusLegendRows,
    handleFitToFleet,
  } = useSiteMapPageData(panels, openOn, statusLabels)

  return (
    <SiteMapStatusLabelsContext.Provider value={statusLabels}>
      <Group
        gap={0}
        w="100%"
        align="stretch"
        // Leaflet stacks its panes at z-index 400 and up, and the map's buttons
        // sit at 500: contained here, so the app shell's header and slide-out
        // navigation (z-index ~100) still draw over the map.
        style={{ flex: 1, minHeight: 0, isolation: 'isolate' }}
      >
        <Box
          pos="relative"
          data-site-map-frame
          style={{ flex: 1, minWidth: 0, overflow: 'hidden' }}
        >
          <MapErrorBoundary>
            <MapContainer
              nodes={filteredNodes}
              onNodeClick={handleNodeClick}
            />
          </MapErrorBoundary>
          {!isPositioningMode && <SiteMapLocationNotSet />}
          <MapControls
            hidden={hasExternalPanelOpen}
            {...(handleFitToFleet ? { onFitToFleet: handleFitToFleet } : {})}
          />
          {!isPositioningMode && (
            <SiteMapStatusLegend
              rows={statusLegendRows}
              withoutPositionLabel={fleetFrame.withoutPositionLabel}
            />
          )}
          <RepositioningBar
            nodeName={repositioningBar.nodeName ?? ''}
          />
          <OverlayPositioningBar />
        </Box>
      </Group>
    </SiteMapStatusLabelsContext.Provider>
  )
}

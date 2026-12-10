// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useCallback, useMemo } from 'react'
import { useSiteMapStore } from './site-map.store'
import { useSiteMapNodes } from './site-map.queries'
import {
  useSiteMapGatewaySync,
  type SiteMapOpening,
} from './site-map-gateway.queries'
import { useSavedOverlayHydration } from './site-map.overlay.queries'
import { useSiteMapPanels } from './site-map-panels.store'
import {
  toFilteredNodesViewModels,
  toFleetFrameViewModel,
  toFleetStatusLegendRows,
  toRepositioningBarViewModel,
} from '../model/site-map.presenters'
import type {
  FleetFrameViewModel,
  FleetStatusLegendRow,
  MarkerStatusLabels,
} from '../model/site-map.presenters'
import type { NodeSummaryDomainEntry as NodeSummary } from '../../../entities/node/model/node-summary.types'

export interface SiteMapPagePanels {
  readonly DevicePanelContent: React.ComponentType<{
    node: NodeSummary
  }>
  readonly GatewayPanelContent: React.ComponentType
}

export interface SiteMapPageData {
  readonly filteredNodes: NodeSummary[]
  readonly repositioningBar: { nodeName: string | null }
  readonly hasExternalPanelOpen: boolean
  /**
   * True only while the operator is dragging something — a marker or the
   * overlay image. Those modes own a bottom bar the legend would collide with;
   * an ordinary side panel does not, and hiding the key while somebody reads a
   * device is exactly backwards.
   */
  readonly isPositioningMode: boolean
  readonly handleNodeClick: (nodeId: string) => void
  readonly fleetFrame: FleetFrameViewModel
  readonly statusLegendRows: FleetStatusLegendRow[]
  /** Null when nothing on the map has coordinates to fit to. */
  readonly handleFitToFleet: (() => void) | null
}

export function useSiteMapPageData(
  panels: SiteMapPagePanels,
  openOn: SiteMapOpening = 'gateway',
  statusLabels?: MarkerStatusLabels
): SiteMapPageData {
  const { nodes } = useSiteMapNodes()
  const filters = useSiteMapStore(s => s.filters)
  const repositioning = useSiteMapStore(s => s.repositioning)
  const originalOverlayBounds = useSiteMapStore(s => s.originalOverlayBounds)
  const selectNode = useSiteMapStore(s => s.selectNode)
  const fitBounds = useSiteMapStore(s => s.fitBounds)

  useSiteMapGatewaySync(nodes, openOn)
  useSavedOverlayHydration()

  const { devicePanelOpen, gatewayPanelOpen } = useSiteMapPanels(
    nodes,
    panels.DevicePanelContent,
    panels.GatewayPanelContent
  )

  const filteredNodes = useMemo(
    () => toFilteredNodesViewModels(nodes, filters),
    [nodes, filters]
  )

  const repositioningBar = useMemo(
    () => toRepositioningBarViewModel(repositioning, nodes),
    [repositioning, nodes]
  )

  const handleNodeClick = useCallback(
    (nodeId: string) => selectNode(nodeId),
    [selectNode]
  )

  // Framed from the filtered set, not the raw one: the button should show what
  // the map is actually drawing, or filtering to one alarm still zooms out to
  // the whole site.
  const fleetFrame = useMemo(
    () => toFleetFrameViewModel(filteredNodes),
    [filteredNodes]
  )

  const statusLegendRows = useMemo(
    () => toFleetStatusLegendRows(filteredNodes, statusLabels),
    [filteredNodes, statusLabels]
  )

  // A fresh array per click on purpose. The map events handler decides whether
  // to refit by comparing the bounds *by reference*, so reusing one would make
  // the button dead after the first press — press, pan away, press again,
  // nothing happens.
  const fleetBounds = fleetFrame.bounds
  const handleFitToFleet = useMemo(
    () =>
      fleetBounds === null
        ? null
        : () =>
            fitBounds([
              [fleetBounds[0][0], fleetBounds[0][1]],
              [fleetBounds[1][0], fleetBounds[1][1]],
            ]),
    [fleetBounds, fitBounds]
  )

  const isRepositioning = repositioning.isActive
  const isOverlayPositioning = originalOverlayBounds !== null
  const hasExternalPanelOpen =
    devicePanelOpen ||
    gatewayPanelOpen ||
    isRepositioning ||
    isOverlayPositioning

  return {
    filteredNodes,
    repositioningBar,
    hasExternalPanelOpen,
    isPositioningMode: isRepositioning || isOverlayPositioning,
    handleNodeClick,
    fleetFrame,
    statusLegendRows,
    handleFitToFleet,
  }
}

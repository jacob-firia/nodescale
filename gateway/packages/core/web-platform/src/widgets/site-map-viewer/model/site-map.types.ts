// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { NodeSummaryDomainEntry } from '../../../entities/node/model/node-summary.types'

// ---------------------------------------------------------------------------
// Site Map display-oriented ViewModels
// ---------------------------------------------------------------------------

/**
 * Map filter state — connectivity and status filters.
 * Canonical definition lives here in domain/; the data layer re-exports it.
 */
export type MapFilters = {
  readonly connectivity: 'all' | 'online' | 'offline'
  readonly status: 'all' | 'alarm' | 'rtn' | 'normal'
}

/** Every device shown: the filters a visit starts with, and Reset returns to. */
export const DEFAULT_MAP_FILTERS: MapFilters = {
  connectivity: 'all',
  status: 'all',
}

/** Whether any filter is hiding devices from the map. */
export function hasActiveMapFilters(filters: MapFilters): boolean {
  return (
    filters.connectivity !== DEFAULT_MAP_FILTERS.connectivity ||
    filters.status !== DEFAULT_MAP_FILTERS.status
  )
}

/**
 * ViewModel for the repositioning bar.
 * Derived from store repositioning state + node list.
 */
export type RepositioningBarViewModel = {
  readonly isActive: boolean
  readonly nodeName: string
  readonly positionLabel: string | null
}

/**
 * Input for filtering nodes — mirrors the shape needed by the filter logic.
 */
export type FilterableNode = {
  readonly online: boolean
  readonly nodeStatus: string
  readonly inService: boolean
}

/**
 * Props for the MapContainer component.
 */
export interface MapContainerProps {
  readonly nodes: NodeSummaryDomainEntry[]
  readonly className?: string
  readonly onMapReady?: (map: import('leaflet').Map) => void
  readonly onNodeClick?: (nodeId: string) => void
  /**
   * When `false`, all user gestures are disabled: dragging, scroll-wheel
   * zoom, double-click zoom, box zoom, keyboard nav, touch zoom, the
   * default tap handler, and the attribution control. The Tier-2 preview
   * tile in `/tags/overview` uses this so the embedded map reads as a
   * static thumbnail (the whole tile is a single navigation target).
   * Defaults to `true` (live `/site-map` page behaviour).
   */
  readonly interactive?: boolean
}

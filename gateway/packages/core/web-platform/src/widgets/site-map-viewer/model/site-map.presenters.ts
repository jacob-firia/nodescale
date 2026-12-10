// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Site Map Presenters
 *
 * Pure transformation functions that produce ViewModels from raw data.
 * NO imports from React, TanStack Query, Zustand, or API layer.
 */

import type {
  RepositioningBarViewModel,
  FilterableNode,
  MapFilters,
} from './site-map.types'
import type { RepositioningInput, NodeNameEntry } from './site-map.builders'
import { STATUS_COLORS } from './site-map.constants'
import { getMarkerStatus } from './node-icons.rules'
import type {
  MarkerStatus,
  NodeStatusDomain,
} from '../../../entities/node/model/node-icons.types'
import { computeFleetShareColor } from '../../../shared/lib/freshness'

// ============================================================================
// Device health color presenters
// ============================================================================

/**
 * Map battery state-of-charge percentage to a Mantine color name.
 * Thresholds: >= 40% green, >= 20% yellow, < 20% red.
 * Aligns with BatteryIndicator canonical thresholds (20%, the low-battery alarm level).
 */
export function toBatteryColorViewModel(
  percentage: number
): 'green' | 'yellow' | 'red' {
  if (percentage >= 40) return 'green'
  if (percentage >= 20) return 'yellow'
  return 'red'
}

/**
 * Map a device's poll success (0-100) to a Mantine color name, with the Mesh
 * badge's cut-offs: above 90 % green, above 60 % yellow, otherwise red.
 * `null` (no reading yet) is gray.
 */
export function toSignalColorViewModel(pct: number | null): string {
  if (pct == null) return 'gray'
  return computeFleetShareColor(pct / 100)
}

// ============================================================================
// toFilteredNodesViewModels
// ============================================================================

/**
 * Filter nodes by connectivity and status.
 * Pure function — no side effects.
 */
export function toFilteredNodesViewModels<T extends FilterableNode>(
  nodes: readonly T[],
  filters: MapFilters
): T[] {
  return nodes.filter(wp => {
    // Connectivity filter
    if (filters.connectivity === 'online' && !wp.online) return false
    if (filters.connectivity === 'offline' && wp.online) return false

    // Status filter. A device out of service is drawn as that, not by its
    // alarm status, so an alarm-state filter does not pick it up either.
    if (filters.status !== 'all' && wp.nodeStatus !== filters.status)
      return false
    if (filters.status !== 'all' && !wp.inService) return false

    return true
  })
}

// ============================================================================
// Fleet framing and the status legend
// ============================================================================

/** A node as far as fleet framing and the status legend are concerned. */
export interface MappableNode {
  readonly lat: number | null
  readonly lng: number | null
  readonly online: boolean
  readonly nodeStatus: NodeStatusDomain
  readonly inService: boolean
}

/**
 * Smallest box the fit will ever produce, in degrees (~90 m).
 *
 * A floor, not a margin. Fitting a single device to its own zero-area box
 * would drive Leaflet to `maxZoom` (21), deep into upscaled-tile
 * territory: one device is framed by its surroundings, not by itself. Widening only the boxes that
 * fall under the floor leaves a real field framed tightly, which is the whole
 * point of the control; padding every box unconditionally would throw away
 * half the screen on the fleet that needs it most.
 */
export const FLEET_BOUNDS_MIN_SPAN_DEG = 0.0008

export interface FleetFrameViewModel {
  /** `[[south, west], [north, east]]`, or null when nothing has a position. */
  readonly bounds: [[number, number], [number, number]] | null
  readonly positionedCount: number
  readonly withoutPositionCount: number
  /** Chip text, or null when every device is placed and there is nothing to say. */
  readonly withoutPositionLabel: string | null
}

/**
 * Frame the devices that actually have coordinates.
 *
 * The unplaced ones are counted rather than dropped silently: a fleet of 105
 * that draws 96 dots looks complete, and "9 devices without position" is the
 * difference between a map the operator trusts and one that quietly lies about
 * how much of the site it is showing.
 */
export function toFleetFrameViewModel(
  nodes: readonly MappableNode[]
): FleetFrameViewModel {
  const placed = nodes.filter(
    (wp): wp is MappableNode & { lat: number; lng: number } =>
      wp.lat !== null && wp.lng !== null
  )
  const withoutPositionCount = nodes.length - placed.length
  const withoutPositionLabel =
    withoutPositionCount === 0
      ? null
      : `${withoutPositionCount} device${withoutPositionCount === 1 ? '' : 's'} without position`

  if (placed.length === 0) {
    return {
      bounds: null,
      positionedCount: 0,
      withoutPositionCount,
      withoutPositionLabel,
    }
  }

  const lats = placed.map(wp => wp.lat)
  const lngs = placed.map(wp => wp.lng)
  const south = Math.min(...lats)
  const north = Math.max(...lats)
  const west = Math.min(...lngs)
  const east = Math.max(...lngs)
  const latPad = Math.max(0, (FLEET_BOUNDS_MIN_SPAN_DEG - (north - south)) / 2)
  const lngPad = Math.max(0, (FLEET_BOUNDS_MIN_SPAN_DEG - (east - west)) / 2)

  return {
    bounds: [
      [south - latPad, west - lngPad],
      [north + latPad, east + lngPad],
    ],
    positionedCount: placed.length,
    withoutPositionCount,
    withoutPositionLabel,
  }
}

/**
 * A product's own words for some marker statuses, replacing the defaults
 * below. Off (empty) by default: a product turns it on by passing it to the
 * site-map page.
 */
export type MarkerStatusLabels = Partial<Record<MarkerStatus, string>>

const MARKER_STATUS_LABELS: Record<MarkerStatus, string> = {
  alarm: 'Alarm',
  rtn: 'Cleared, unacked',
  acknowledged: 'Acknowledged',
  normal: 'Normal',
  online: 'Normal',
  offline: 'Offline',
  pending: 'Commissioning',
  outOfService: 'Out of service',
}

/**
 * The word for a marker colour. Shared by the legend and the dot hover tooltip
 * so a dot cannot be called one thing on hover and another in the key.
 */
export function toMarkerStatusLabel(
  status: MarkerStatus,
  labels: MarkerStatusLabels = {}
): string {
  return labels[status] ?? MARKER_STATUS_LABELS[status]
}

const MARKER_STATUS_PHRASES: Record<MarkerStatus, string> = {
  alarm: 'in alarm',
  rtn: 'alarm cleared, unacked',
  acknowledged: 'alarm acknowledged',
  normal: 'normal',
  online: 'normal',
  offline: 'offline',
  pending: 'commissioning',
  outOfService: 'out of service',
}

/**
 * A marker's accessible name: the device and its state, as a screen reader
 * says it ("Cold Storage A, in alarm"). The marker is a button that opens the
 * device's panel, and its drawn label is part of an image, so without this
 * name a screen reader announces only "button". A product's own word for a
 * status is said as the legend shows it, lower-cased.
 */
export function toMarkerAccessibleName(
  name: string,
  status: MarkerStatus,
  labels: MarkerStatusLabels = {}
): string {
  const own = labels[status]
  return `${name}, ${own !== undefined ? own.toLowerCase() : MARKER_STATUS_PHRASES[status]}`
}

/**
 * Legend rows, worst first. `online` is folded into `normal` on purpose — the
 * two share a hex, so listing them separately would promise a distinction the
 * map cannot draw.
 */
const LEGEND_STATUS_ORDER: ReadonlyArray<{
  readonly status: MarkerStatus
  readonly matches: ReadonlyArray<MarkerStatus>
}> = [
  { status: 'alarm', matches: ['alarm'] },
  { status: 'rtn', matches: ['rtn'] },
  { status: 'acknowledged', matches: ['acknowledged'] },
  { status: 'normal', matches: ['normal', 'online'] },
  { status: 'pending', matches: ['pending'] },
  { status: 'offline', matches: ['offline'] },
  { status: 'outOfService', matches: ['outOfService'] },
]

export interface FleetStatusLegendRow {
  readonly status: MarkerStatus
  readonly label: string
  readonly color: string
  readonly count: number
}

/**
 * Count the fleet by the same status the markers are drawn from.
 *
 * Derived through `getMarkerStatus` rather than the raw `nodeStatus` so a
 * row can never disagree with the dot it explains — an offline device reads
 * "Offline" in both places because both asked the same function.
 */
export function toFleetStatusLegendRows(
  nodes: readonly MappableNode[],
  labels: MarkerStatusLabels = {}
): FleetStatusLegendRow[] {
  const counts = new Map<MarkerStatus, number>()
  for (const wp of nodes) {
    const status = getMarkerStatus(wp.nodeStatus, wp.online, wp.inService)
    counts.set(status, (counts.get(status) ?? 0) + 1)
  }

  return LEGEND_STATUS_ORDER.map(row => ({
    status: row.status,
    label: toMarkerStatusLabel(row.status, labels),
    color: STATUS_COLORS[row.status].bg,
    count: row.matches.reduce((sum, s) => sum + (counts.get(s) ?? 0), 0),
  }))
}

// ============================================================================
// toRepositioningBarViewModel
// ============================================================================

/**
 * Transforms repositioning state + node names into a repositioning bar ViewModel.
 */
export function toRepositioningBarViewModel(
  repositioning: RepositioningInput,
  nodes: readonly NodeNameEntry[]
): RepositioningBarViewModel {
  if (!repositioning.isActive) {
    return {
      isActive: false,
      nodeName: 'Device',
      positionLabel: null,
    }
  }

  const nodeEntry = repositioning.nodeId
    ? nodes.find(w => w.id === repositioning.nodeId)
    : undefined

  const nodeName =
    repositioning.target === 'gateway'
      ? 'Gateway'
      : (nodeEntry?.name ?? repositioning.nodeId ?? 'Device')

  const positionLabel = repositioning.currentDragPosition
    ? `${repositioning.currentDragPosition.lat.toFixed(6)}, ${repositioning.currentDragPosition.lng.toFixed(6)}`
    : null

  return {
    isActive: true,
    nodeName,
    positionLabel,
  }
}

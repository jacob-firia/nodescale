// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * NodeMarker Component
 *
 * Renders a single node marker on the map.
 * Memoized for performance optimization.
 *
 * The marker reports device status and position, and nothing about a pending
 * position write. Dragging or "place at my location" writes the device's
 * `node.lat`/`node.lon`; the reported-vs-target readout for an outstanding
 * write lives in the device panel that the marker's tap opens, not on the pin
 * — a map marker has no room for two coordinates, and the popover that once
 * carried them re-measured itself on every render and panned the map into an
 * update loop.
 */

import React, { useCallback, useMemo, useRef, useEffect } from 'react'
import { Marker, Tooltip } from './site-map-viewer-leaflet'
import type { Marker as LeafletMarker, LeafletMouseEvent } from 'leaflet'

import { resolveDeviceKindDefinition } from '@iot/web-platform'

import type { NodeSummaryDomainEntry as NodeSummary } from '../../../entities/node/model/node-summary.types'
import { useSiteMapStore } from '../api/site-map.store'
import {
  getMarkerStatus,
  getNodeMarkerState,
  isDotModeActive,
} from '../model/node-icons.rules'
import {
  toMarkerAccessibleName,
  toMarkerStatusLabel,
} from '../model/site-map.presenters'
import type { LabelPlacement } from '../model/label-placement.rules'
import { createNodeIcon } from './site-map-viewer-site-map-icon-factory'
import { useSiteMapStatusLabels } from './site-map-status-labels.context'

interface NodeMarkerProps {
  readonly node: NodeSummary
  readonly onNodeClick?: (nodeId: string) => void
  readonly showLabel?: boolean
  readonly labelPlacement?: LabelPlacement
}

function NodeMarkerComponent({
  node,
  onNodeClick,
  showLabel,
  labelPlacement,
}: NodeMarkerProps): React.ReactElement | null {
  const markerRef = useRef<LeafletMarker | null>(null)
  const statusLabels = useSiteMapStatusLabels()

  // Use granular selectors for better performance
  const selectedId = useSiteMapStore(s => s.selectedNodeId)
  const highlightedId = useSiteMapStore(s => s.highlightedNodeId)
  const repositioningNodeId = useSiteMapStore(
    s => s.repositioning.nodeId
  )
  const isRepositioningActive = useSiteMapStore(s => s.repositioning.isActive)
  const currentDragPosition = useSiteMapStore(
    s => s.repositioning.currentDragPosition
  )
  const originalOverlayBounds = useSiteMapStore(s => s.originalOverlayBounds)
  const updateDragPosition = useSiteMapStore(s => s.updateDragPosition)
  const dotModeEnabled = useSiteMapStore(s => s.dotModeEnabled)

  const isOverlayMode = originalOverlayBounds !== null
  const isSelected = node.id === selectedId
  const isHighlighted = node.id === highlightedId
  const isBeingRepositioned =
    isRepositioningActive && repositioningNodeId === node.id
  const isOtherRepositioning = isRepositioningActive && !isBeingRepositioned

  const status = getMarkerStatus(
    node.nodeStatus,
    node.online,
    node.inService
  )

  const markerState = useMemo(
    () =>
      getNodeMarkerState(
        status,
        isSelected,
        isHighlighted,
        isBeingRepositioned,
        isOtherRepositioning,
        isOverlayMode,
        dotModeEnabled
      ),
    [
      status,
      isSelected,
      isHighlighted,
      isBeingRepositioned,
      isOtherRepositioning,
      isOverlayMode,
      dotModeEnabled,
    ]
  )

  // The marker's outline and glyph come from the registry, not from this
  // widget: it is the render edge that holds the whole node, so it resolves
  // the kind here and hands the renderer geometry. A device no pack claims
  // resolves to `undefined` and draws a bare circle.
  const marker = resolveDeviceKindDefinition(node)?.mapMarker

  const isDotMode = isDotModeActive(dotModeEnabled, isOverlayMode)

  /*
    No ring for a position the device has not taken yet. A pin has
    no room for two values, so a coloured halo could only assert that
    something is unsettled without saying what — and on a map of forty rows
    that reads as forty faults. The popup carries the pair instead, and the
    pin goes back to meaning only what it has always meant: device status.
  */
  const icon = useMemo(
    () =>
      createNodeIcon(status, markerState, {
        marker,
        name: node.name,
        showLabel,
        labelPlacement,
        isDotMode,
      }),
    [
      status,
      markerState,
      marker,
      node.name,
      showLabel,
      labelPlacement,
      isDotMode,
    ]
  )

  // Leaflet makes the marker a button but gives a div icon no name, and the
  // label drawn inside it is part of an image. Name it, with its state, after
  // each icon swap.
  const accessibleName = toMarkerAccessibleName(
    node.name,
    status,
    statusLabels
  )
  useEffect(() => {
    markerRef.current?.getElement()?.setAttribute('aria-label', accessibleName)
  }, [icon, accessibleName])

  // Get position - use drag position if actively repositioning
  const position = useMemo(() => {
    if (isBeingRepositioned && currentDragPosition) {
      return currentDragPosition
    }
    return { lat: node.lat ?? 0, lng: node.lng ?? 0 }
  }, [node.lat, node.lng, isBeingRepositioned, currentDragPosition])

  const handleClick = useCallback(
    (e: LeafletMouseEvent) => {
      if (isOverlayMode) return
      e.originalEvent.stopPropagation()
      if (onNodeClick) {
        onNodeClick(node.id)
      }
    },
    [node.id, isOverlayMode, onNodeClick]
  )

  const handleDrag = useCallback(() => {
    if (markerRef.current) {
      const latlng = markerRef.current.getLatLng()
      updateDragPosition(latlng.lat, latlng.lng)
    }
  }, [updateDragPosition])

  const effectiveOpacity = markerState.opacity

  useEffect(() => {
    if (markerRef.current) {
      markerRef.current.setOpacity(effectiveOpacity)
      const element = markerRef.current.getElement()
      if (element) {
        element.style.pointerEvents = isOverlayMode ? 'none' : 'auto'
      }
    }
  }, [effectiveOpacity, isOverlayMode])

  // Don't render if no valid position (null coordinates from API)
  // Note: (0,0) is a valid coordinate (Gulf of Guinea), so we check for null instead
  if (node.lat === null || node.lng === null) {
    return null
  }

  return (
    <Marker
      ref={markerRef}
      position={[position.lat, position.lng]}
      icon={icon}
      draggable={isBeingRepositioned}
      opacity={effectiveOpacity}
      zIndexOffset={markerState.zIndexOffset}
      eventHandlers={{
        click: handleClick,
        drag: handleDrag,
        dragend: handleDrag,
      }}
    >
      {/*
        A dot carries a colour and nothing else, so hovering has to give the
        name back. Only mounted in dot mode: at full size the marker already
        draws its own label and a second copy on hover is just noise.
      */}
      {isDotMode && (
        <Tooltip direction="top" offset={[0, -8]} opacity={1}>
          {node.name} — {toMarkerStatusLabel(status, statusLabels)}
        </Tooltip>
      )}
    </Marker>
  )
}

// Memoize to prevent unnecessary re-renders when parent updates
export const NodeMarker = React.memo(NodeMarkerComponent)

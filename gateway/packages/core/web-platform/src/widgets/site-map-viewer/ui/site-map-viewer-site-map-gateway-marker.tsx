// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * GatewayMarker Component
 *
 * Renders the gateway location marker on the map. A click opens the
 * gateway's panel; while the gateway is being repositioned the marker drags,
 * as a device's does.
 */

import { useCallback, useMemo, useRef, useEffect } from 'react'
import { Marker } from './site-map-viewer-leaflet'
import type { LeafletMouseEvent, Marker as LeafletMarker } from 'leaflet'

import { useSiteMapStore } from '../api/site-map.store'
import { Z_INDEX, GATEWAY_ICON_SIZE } from '../model/site-map.constants'
import { createGatewayIcon } from './site-map-viewer-site-map-icon-factory'

export function GatewayMarker(): React.ReactElement | null {
  const markerRef = useRef<LeafletMarker | null>(null)

  const gateway = useSiteMapStore(s => s.gateway)
  const originalOverlayBounds = useSiteMapStore(s => s.originalOverlayBounds)
  const dotModeEnabled = useSiteMapStore(s => s.dotModeEnabled)
  const repositioningActive = useSiteMapStore(s => s.repositioning.isActive)
  const isBeingRepositioned = useSiteMapStore(
    s => s.repositioning.isActive && s.repositioning.target === 'gateway'
  )
  const dragPosition = useSiteMapStore(s => s.repositioning.currentDragPosition)
  const updateDragPosition = useSiteMapStore(s => s.updateDragPosition)
  const selectGateway = useSiteMapStore(s => s.selectGateway)

  const isOverlayMode = originalOverlayBounds !== null

  const handleClick = useCallback(
    (e: LeafletMouseEvent) => {
      // Not while anything is being placed: the click belongs to the drag.
      if (isOverlayMode || repositioningActive) return
      e.originalEvent.stopPropagation()
      selectGateway()
    },
    [isOverlayMode, repositioningActive, selectGateway]
  )

  const handleDrag = useCallback(() => {
    if (markerRef.current) {
      const latlng = markerRef.current.getLatLng()
      updateDragPosition(latlng.lat, latlng.lng)
    }
  }, [updateDragPosition])

  const icon = useMemo(
    () =>
      createGatewayIcon(
        dotModeEnabled ? GATEWAY_ICON_SIZE.DOT : GATEWAY_ICON_SIZE.NORMAL
      ),
    [dotModeEnabled]
  )

  // Leaflet makes the marker a button but gives a div icon no name.
  useEffect(() => {
    markerRef.current?.getElement()?.setAttribute('aria-label', 'Gateway')
  }, [icon, gateway])

  useEffect(() => {
    if (markerRef.current) {
      markerRef.current.setOpacity(isOverlayMode ? 0.3 : 1)

      const element = markerRef.current.getElement()
      if (element) {
        element.style.pointerEvents = isOverlayMode ? 'none' : 'auto'
      }
    }
  }, [isOverlayMode])

  if (!gateway) {
    return null
  }

  const position = isBeingRepositioned && dragPosition ? dragPosition : gateway

  return (
    <Marker
      ref={markerRef}
      position={[position.lat, position.lng]}
      icon={icon}
      draggable={isBeingRepositioned}
      // Above the devices while it is the one being dragged.
      zIndexOffset={
        isBeingRepositioned ? Z_INDEX.SELECTED_MARKER : Z_INDEX.GATEWAY_MARKER
      }
      opacity={isOverlayMode ? 0.3 : 1}
      eventHandlers={{
        click: handleClick,
        drag: handleDrag,
        dragend: handleDrag,
      }}
    />
  )
}

// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * OverlayImage Component
 *
 * Renders an image overlay on the map with optional positioning handles.
 */

import { useCallback, useMemo } from 'react'
import { ImageOverlay, Rectangle, Marker } from './site-map-viewer-leaflet'
import L from 'leaflet'

import { useSiteMapStore } from '../api/site-map.store'
import { Z_INDEX } from '../model/site-map.constants'

function createHandleIcon(type: 'corner' | 'side' | 'center'): L.DivIcon {
  const configs = {
    corner: { className: 'overlay-handle', size: 12 },
    side: { className: 'overlay-side-handle', size: 10 },
    center: { className: 'overlay-center', size: 16 },
  }
  const config = configs[type]
  return L.divIcon({
    html: '',
    className: config.className,
    iconSize: [config.size, config.size],
    iconAnchor: [config.size / 2, config.size / 2],
  })
}

interface HandleDragEvent {
  target: { getLatLng(): L.LatLng }
}

interface OverlayHandlesProps {
  bounds: L.LatLngBounds
  onBoundsChange: (bounds: [[number, number], [number, number]]) => void
}

function OverlayHandles({
  bounds,
  onBoundsChange,
}: OverlayHandlesProps): React.ReactElement {
  const nw = bounds.getNorthWest()
  const ne = bounds.getNorthEast()
  const se = bounds.getSouthEast()
  const sw = bounds.getSouthWest()

  const north = L.latLng(nw.lat, (nw.lng + ne.lng) / 2)
  const east = L.latLng((ne.lat + se.lat) / 2, ne.lng)
  const south = L.latLng(sw.lat, (sw.lng + se.lng) / 2)
  const west = L.latLng((nw.lat + sw.lat) / 2, nw.lng)
  const center = bounds.getCenter()

  const cornerIcon = useMemo(() => createHandleIcon('corner'), [])
  const sideIcon = useMemo(() => createHandleIcon('side'), [])
  const centerIcon = useMemo(() => createHandleIcon('center'), [])

  const updateFromCorner = useCallback(
    (corner: string, newPos: L.LatLng) => {
      let n = bounds.getNorth(),
        s = bounds.getSouth(),
        e = bounds.getEast(),
        w = bounds.getWest()
      if (corner === 'nw') {
        n = newPos.lat
        w = newPos.lng
      } else if (corner === 'ne') {
        n = newPos.lat
        e = newPos.lng
      } else if (corner === 'se') {
        s = newPos.lat
        e = newPos.lng
      } else if (corner === 'sw') {
        s = newPos.lat
        w = newPos.lng
      }
      onBoundsChange([
        [s, w],
        [n, e],
      ])
    },
    [bounds, onBoundsChange]
  )

  const updateFromSide = useCallback(
    (side: string, newPos: L.LatLng) => {
      let n = bounds.getNorth(),
        s = bounds.getSouth(),
        e = bounds.getEast(),
        w = bounds.getWest()
      if (side === 'n') n = newPos.lat
      else if (side === 's') s = newPos.lat
      else if (side === 'e') e = newPos.lng
      else if (side === 'w') w = newPos.lng
      onBoundsChange([
        [s, w],
        [n, e],
      ])
    },
    [bounds, onBoundsChange]
  )

  const moveOverlay = useCallback(
    (newCenter: L.LatLng) => {
      const curr = bounds.getCenter()
      const latDiff = newCenter.lat - curr.lat
      const lngDiff = newCenter.lng - curr.lng
      onBoundsChange([
        [bounds.getSouth() + latDiff, bounds.getWest() + lngDiff],
        [bounds.getNorth() + latDiff, bounds.getEast() + lngDiff],
      ])
    },
    [bounds, onBoundsChange]
  )

  const mkCorner = (name: string) => ({
    drag: (e: HandleDragEvent) => updateFromCorner(name, e.target.getLatLng()),
  })

  const mkSide = (name: string) => ({
    drag: (e: HandleDragEvent) => updateFromSide(name, e.target.getLatLng()),
  })

  return (
    <>
      <Rectangle
        bounds={bounds}
        pathOptions={{
          color: 'var(--mantine-color-blue-6)',
          weight: 3,
          dashArray: '10, 10',
          fill: false,
        }}
      />
      <Marker
        position={nw}
        icon={cornerIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkCorner('nw')}
      />
      <Marker
        position={ne}
        icon={cornerIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkCorner('ne')}
      />
      <Marker
        position={se}
        icon={cornerIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkCorner('se')}
      />
      <Marker
        position={sw}
        icon={cornerIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkCorner('sw')}
      />
      <Marker
        position={north}
        icon={sideIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkSide('n')}
      />
      <Marker
        position={east}
        icon={sideIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkSide('e')}
      />
      <Marker
        position={south}
        icon={sideIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkSide('s')}
      />
      <Marker
        position={west}
        icon={sideIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={mkSide('w')}
      />
      <Marker
        position={center}
        icon={centerIcon}
        draggable
        zIndexOffset={Z_INDEX.OVERLAY_HANDLE}
        eventHandlers={{
          drag: (e: HandleDragEvent) => moveOverlay(e.target.getLatLng()),
        }}
      />
    </>
  )
}

export function OverlayImage(): React.ReactElement | null {
  const overlay = useSiteMapStore(s => s.overlay)
  const originalOverlayBounds = useSiteMapStore(s => s.originalOverlayBounds)
  const updateOverlayBounds = useSiteMapStore(s => s.updateOverlayBounds)

  const isPositioningMode = originalOverlayBounds !== null

  const leafletBounds = useMemo(() => {
    if (!overlay) return null
    return L.latLngBounds(overlay.bounds)
  }, [overlay])

  const handleBoundsChange = useCallback(
    (bounds: [[number, number], [number, number]]) => {
      updateOverlayBounds(bounds)
    },
    [updateOverlayBounds]
  )

  if (!overlay || !leafletBounds) return null

  return (
    <>
      <ImageOverlay
        url={overlay.url}
        bounds={leafletBounds}
        opacity={overlay.opacity / 100}
        interactive={false}
        pane="tilePane"
        // Tile layers default to z-index 1 inside this pane, and the base
        // TileLayer is keyed on map type + theme, so a satellite or theme
        // toggle appends a fresh tile container after this image. Without an
        // explicit higher z-index, DOM order then paints tiles over the
        // overlay and it "disappears".
        zIndex={2}
      />
      {isPositioningMode && (
        <OverlayHandles
          bounds={leafletBounds}
          onBoundsChange={handleBoundsChange}
        />
      )}
    </>
  )
}

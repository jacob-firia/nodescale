// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useEffect, useRef } from 'react'
import { useMap, useMapEvents } from './site-map-viewer-leaflet'
import type { Map as LeafletMap } from 'leaflet'
import { useSiteMapStore } from '../api/site-map.store'
import { fitPadding } from '../model/fit-padding.rules'
import { mapControlBoxes } from './site-map-viewer-map-control-boxes'

/**
 * How far a fitted marker's centre keeps from a control's edge: half a device
 * marker and 10 px, about half the gateway's hexagon. Names may then sit
 * beside a corner control; placing them keeps them clear of it.
 */
const FIT_CLEARANCE = 32

interface MapEventsHandlerProps {
  readonly onMapReady?: (map: LeafletMap) => void
}

export function MapEventsHandler({ onMapReady }: MapEventsHandlerProps): null {
  const map = useMap()
  const updateViewportBounds = useSiteMapStore(s => s.updateViewportBounds)
  const setMapView = useSiteMapStore(s => s.setMapView)
  const mapView = useSiteMapStore(s => s.mapView)
  const prevMapView = useRef(mapView)

  useEffect(() => {
    if (onMapReady) onMapReady(map)
  }, [map, onMapReady])

  useMapEvents({
    moveend: () => {
      const center = map.getCenter()
      const zoom = map.getZoom()
      const bounds = map.getBounds()

      updateViewportBounds({
        north: bounds.getNorth(),
        south: bounds.getSouth(),
        east: bounds.getEast(),
        west: bounds.getWest(),
      })

      const currentView = useSiteMapStore.getState().mapView
      if (
        currentView.center.lat !== center.lat ||
        currentView.center.lng !== center.lng ||
        currentView.zoom !== zoom
      ) {
        setMapView({ lat: center.lat, lng: center.lng }, zoom, false)
      }
    },
  })

  useEffect(() => {
    const prev = prevMapView.current
    const curr = mapView

    if (
      curr.bounds !== null &&
      (curr.bounds !== prev.bounds || curr.animate !== prev.animate)
    ) {
      // Framed clear of the controls drawn over the map, so that no marker
      // or name opens under the layers button or the legend.
      const size = map.getSize()
      const padding = fitPadding(
        mapControlBoxes(map),
        { width: size.x, height: size.y },
        FIT_CLEARANCE
      )
      // Fitted exactly. The map snaps its zoom to half levels so that each
      // zoom step stops somewhere useful; a fit snapped down the same way
      // can leave the fleet at little more than two thirds of the window.
      // Leaflet settles the zoom before it returns (animated or not), and
      // the next zoom step snaps back to a half level.
      const snap = map.options.zoomSnap
      map.options.zoomSnap = 0
      try {
        map.fitBounds(curr.bounds, {
          paddingTopLeft: padding.topLeft,
          paddingBottomRight: padding.bottomRight,
          animate: curr.animate,
        })
      } finally {
        map.options.zoomSnap = snap
      }
    } else if (
      (curr.center.lat !== prev.center.lat ||
        curr.center.lng !== prev.center.lng ||
        curr.zoom !== prev.zoom) &&
      curr.animate
    ) {
      map.setView([curr.center.lat, curr.center.lng], curr.zoom, {
        animate: curr.animate,
      })
    }

    prevMapView.current = curr
  }, [map, mapView])

  useEffect(() => {
    const bounds = map.getBounds()
    updateViewportBounds({
      north: bounds.getNorth(),
      south: bounds.getSouth(),
      east: bounds.getEast(),
      west: bounds.getWest(),
    })
  }, [map, updateViewportBounds])

  return null
}

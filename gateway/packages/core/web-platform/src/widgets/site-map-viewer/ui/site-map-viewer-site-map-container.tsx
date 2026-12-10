// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * MapContainer Component
 *
 * The site map's Leaflet map: its base layer, then each layer drawn over it.
 */

import { useCallback, useEffect, useRef } from 'react'
import type { Map as LeafletMapInstance } from 'leaflet'
import { Box } from '@mantine/core'

import type { MapContainerProps } from '../model/site-map.types'
import {
  Z_INDEX,
  MAP_DEFAULTS,
  TILE_MAX_NATIVE_ZOOM,
} from '../model/site-map.constants'
import { useSiteMapState } from './site-map-viewer-site-map-use-site-map-state'
import { NodeMarkers } from './site-map-viewer-site-map-node-markers'
import { GatewayMarker } from './site-map-viewer-site-map-gateway-marker'
import { UserLocationMarker } from './site-map-viewer-site-map-user-location-marker'
import { OverlayImage } from './site-map-viewer-site-map-overlay-image'
import { MeshOverlay } from './site-map-viewer-site-map-mesh-overlay'
import { MapEventsHandler } from './site-map-viewer-site-map-events-handler'
import { MapLoadingSkeleton } from './site-map-viewer-site-map-skeleton'
import { AssetTagMarkers } from './site-map-viewer-site-map-asset-tag-markers'
import { LeafletMap, TileLayer, useMap } from './site-map-viewer-leaflet'
import { TILE_REFERRER_POLICY } from './site-map-viewer-site-map-tile-layers'

/** The plain grid the nodes sit on when the product supplies no base layer. */
const BLANK_GRID = {
  backgroundImage:
    'linear-gradient(var(--mantine-color-default-border) 1px, transparent 1px), ' +
    'linear-gradient(90deg, var(--mantine-color-default-border) 1px, transparent 1px)',
  backgroundSize: '48px 48px',
} as const

function AssetTagPaneRegistrar() {
  const map = useMap()
  useEffect(() => {
    if (!map.getPane('assetTagPane')) {
      map.createPane('assetTagPane').style.zIndex = String(
        Z_INDEX.ASSET_TAG_MARKER
      )
    }
  }, [map])
  return null
}

export function MapContainer({
  nodes,
  className,
  onMapReady,
  onNodeClick,
  interactive = true,
}: MapContainerProps): React.ReactElement {
  const mapRef = useRef<LeafletMapInstance | null>(null)
  const { mapView, gatewayReady, mapType, overlay, isDark, tileConfig } =
    useSiteMapState()

  const handleMapReady = useCallback(
    (map: LeafletMapInstance) => {
      mapRef.current = map
      if (onMapReady) onMapReady(map)
    },
    [onMapReady]
  )

  if (!gatewayReady) return <MapLoadingSkeleton className={className} />

  return (
    <Box pos="relative" w="100%" h="100%" className={className}>
      <LeafletMap
        center={[mapView.center.lat, mapView.center.lng]}
        zoom={mapView.zoom}
        options={{
          zoomControl: false,
          // Row-level zoom, and half-level steps so getting there does not
          // overshoot. Both belong on the map, not the tile layer — the tile
          // layer only decides where real imagery stops.
          maxZoom: MAP_DEFAULTS.MAX_ZOOM,
          zoomDelta: MAP_DEFAULTS.ZOOM_DELTA,
          zoomSnap: MAP_DEFAULTS.ZOOM_SNAP,
          scrollWheelZoom: interactive,
          attributionControl: interactive,
          dragging: interactive,
          doubleClickZoom: interactive,
          boxZoom: interactive,
          keyboard: interactive,
          touchZoom: interactive,
        }}
        style={{
          width: '100%',
          height: '100%',
          background: 'var(--mantine-color-body)',
          ...(tileConfig ? {} : BLANK_GRID),
        }}
      >
        {tileConfig && (
          <TileLayer
            key={`${mapType}-${isDark ? 'dark' : 'light'}`}
            url={tileConfig.url}
            attribution={tileConfig.attribution}
            maxZoom={MAP_DEFAULTS.MAX_ZOOM}
            maxNativeZoom={tileConfig.maxNativeZoom ?? TILE_MAX_NATIVE_ZOOM}
            referrerPolicy={TILE_REFERRER_POLICY}
          />
        )}
        {tileConfig?.labelsUrl && (
          <TileLayer
            key={`${mapType}-${isDark ? 'dark' : 'light'}-labels`}
            url={tileConfig.labelsUrl}
            maxZoom={MAP_DEFAULTS.MAX_ZOOM}
            maxNativeZoom={tileConfig.maxNativeZoom ?? TILE_MAX_NATIVE_ZOOM}
            referrerPolicy={TILE_REFERRER_POLICY}
          />
        )}
        <MapEventsHandler onMapReady={handleMapReady} />
        <AssetTagPaneRegistrar />
        {overlay && <OverlayImage />}
        <MeshOverlay nodes={nodes} />
        <AssetTagMarkers />
        <GatewayMarker />
        <UserLocationMarker />
        <NodeMarkers
          nodes={nodes}
          onNodeClick={onNodeClick}
        />
      </LeafletMap>
    </Box>
  )
}

// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { useSiteMapStore } from '../api/site-map.store'
import {
  useMapTheme,
  useIsDarkTheme,
  type TileConfig,
} from './site-map-viewer-site-map-use-map-theme'

export interface SiteMapStateData {
  readonly mapView: {
    center: { lat: number; lng: number }
    zoom: number
    animate?: boolean
  }
  readonly gatewayReady: boolean
  readonly mapType: 'street' | 'satellite'
  readonly overlay: { url: string; bounds: unknown; opacity: number } | null
  readonly isDark: boolean
  /** The base layer, or null when the product supplies none: the map is a plain grid. */
  readonly tileConfig: TileConfig | null
}

export function useSiteMapState(): SiteMapStateData {
  const mapView = useSiteMapStore(s => s.mapView)
  const gatewayReady = useSiteMapStore(s => s.gatewayReady)
  const mapType = useSiteMapStore(s => s.mapType)
  const overlay = useSiteMapStore(s => s.overlay)
  const isDark = useIsDarkTheme()
  const tileConfig = useMapTheme(mapType, isDark)

  return { mapView, gatewayReady, mapType, overlay, isDark, tileConfig }
}

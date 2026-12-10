// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Map Theme Hook
 *
 * Picks the product's base layer (`site-map-viewer-site-map-tile-layers.tsx`)
 * for the map type and the current theme. Reactively updates when either
 * changes, and gives null when the product supplies no layers.
 */

import { useMemo } from 'react'
import { useComputedColorScheme } from '@mantine/core'
import {
  useMapTileLayers,
  type TileConfig,
} from './site-map-viewer-site-map-tile-layers'

export type { TileConfig } from './site-map-viewer-site-map-tile-layers'

/**
 * Get the base layer for the map type and theme, or null when there is none.
 * Satellite falls back to the street map when the product has no imagery.
 */
export function useMapTheme(
  mapType: 'street' | 'satellite',
  isDark: boolean
): TileConfig | null {
  const layers = useMapTileLayers()
  return useMemo(() => {
    if (!layers) return null
    if (mapType === 'satellite' && layers.satellite) return layers.satellite
    return isDark ? layers.street.dark : layers.street.light
  }, [layers, mapType, isDark])
}

/**
 * Detect if the current theme is dark.
 * Uses Mantine's computed color scheme.
 * Automatically resolves 'auto' to actual light/dark based on system preference.
 */
export function useIsDarkTheme(): boolean {
  const colorScheme = useComputedColorScheme('dark')
  return colorScheme === 'dark'
}

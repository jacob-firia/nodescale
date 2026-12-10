// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where a newly uploaded site-plan image first lands on the map.
 *
 * Pure: no React, no store. The operator then drags and stretches it into
 * place, so the only job here is to put it somewhere they can see.
 */

type Bounds = [[number, number], [number, number]]

interface ViewportBounds {
  readonly north: number
  readonly south: number
  readonly east: number
  readonly west: number
}

/** Half the side of the box used before the map has reported its viewport. */
const FALLBACK_HALF_SPAN_DEG = 0.0025

/**
 * Inside the visible viewport when the map has reported one; before that, a
 * small box on whatever the map is centred on. Never a fixed place: a site
 * plan dropped at a hard-coded point lands off screen at every other site.
 */
export function initialOverlayBounds(
  viewportBounds: ViewportBounds | null,
  mapCenter: { readonly lat: number; readonly lng: number }
): Bounds {
  if (viewportBounds) {
    const height = viewportBounds.north - viewportBounds.south
    const width = viewportBounds.east - viewportBounds.west
    const overlayHeight = height * 0.25
    const overlayWidth = width * 0.4
    const overlayNorth = viewportBounds.north - height * 0.1
    const overlaySouth = overlayNorth - overlayHeight
    const overlayWest = viewportBounds.west + width * 0.3
    const overlayEast = overlayWest + overlayWidth
    return [
      [overlaySouth, overlayWest],
      [overlayNorth, overlayEast],
    ]
  }
  const { lat, lng } = mapCenter
  return [
    [lat - FALLBACK_HALF_SPAN_DEG, lng - FALLBACK_HALF_SPAN_DEG],
    [lat + FALLBACK_HALF_SPAN_DEG, lng + FALLBACK_HALF_SPAN_DEG],
  ]
}

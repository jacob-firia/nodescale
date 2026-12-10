// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import type { Map as LeafletMap } from 'leaflet'
import type { Box } from '../model/label-placement.rules'

/**
 * The boxes, in the map's container pixels, of the controls drawn over the
 * map (the layers and locate buttons, the legend: each marks itself with
 * `data-map-control`) and of any further elements `extra` selects inside the
 * map itself.
 */
export function mapControlBoxes(map: LeafletMap, extra?: string): Box[] {
  const container = map.getContainer()
  const origin = container.getBoundingClientRect()
  const frame = container.closest('[data-site-map-frame]') ?? container
  const elements = [
    ...frame.querySelectorAll('[data-map-control]'),
    ...(extra ? container.querySelectorAll(extra) : []),
  ]
  return elements.map(el => {
    const r = el.getBoundingClientRect()
    return {
      left: r.left - origin.left,
      right: r.right - origin.left,
      top: r.top - origin.top,
      bottom: r.bottom - origin.top,
    }
  })
}

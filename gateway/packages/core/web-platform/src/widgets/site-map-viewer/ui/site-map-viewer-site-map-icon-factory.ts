// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Site Map Icon Factory
 *
 * Creates Leaflet DivIcon instances for map markers.
 * Lives in ui/ because it depends on Leaflet (an npm package), making it
 * ineligible for the domain/ layer which must be pure TypeScript.
 */

import L from 'leaflet'
import type {
  MarkerStatus,
  NodeMarkerState,
  NodeIconData,
} from '../../../entities/node/model/node-icons.types'
import {
  renderNodeSvg,
  getCornerBracketsHtml,
  getDragIndicatorHtml,
  renderGatewaySvg,
} from '../model/node-icons.rules'
import { GATEWAY_ICON_SIZE } from '../model/site-map.constants'

/**
 * Create a Leaflet DivIcon for a node.
 *
 * The icon reports device status and nothing else. It briefly also wore a
 * coloured ring for a position the device had not taken yet; that went,
 * because a pin has no room for the two values that would explain the
 * ring, and forty ringed pins on a site map read as forty faults.
 */
export function createNodeIcon(
  status: MarkerStatus,
  state: NodeMarkerState,
  data: NodeIconData,
  colorOverride?: string
): L.DivIcon {
  const svgContent = renderNodeSvg(
    state.size,
    status,
    state.isSelected,
    data,
    colorOverride
  )

  const iconHtml = `
    <div class="node-icon-wrapper" style="--icon-size: ${state.size}px;">
      <div class="${state.cssClasses}" style="--icon-size: ${state.size}px;">
        ${svgContent}
        ${state.isEditing ? getCornerBracketsHtml(state.size) : ''}
      </div>
      ${state.isEditing ? getDragIndicatorHtml() : ''}
    </div>
  `
  const anchor = state.size / 2
  return L.divIcon({
    html: iconHtml,
    className: 'custom-node-marker',
    iconSize: [state.size, state.size],
    iconAnchor: [anchor, anchor],
    popupAnchor: [0, -anchor],
  })
}

/**
 * Create a Leaflet DivIcon for the gateway.
 *
 * Sized by the caller so dot mode can shrink it: at its normal 108 px the
 * gateway hexagon blots out whichever rows of nodes happen to sit near it,
 * which is exactly the readability problem dot mode exists to fix.
 */
export function createGatewayIcon(
  size: number = GATEWAY_ICON_SIZE.NORMAL
): L.DivIcon {
  const anchor = size / 2
  return L.divIcon({
    html: renderGatewaySvg(size),
    className: 'custom-gateway-marker',
    iconSize: [size, size],
    iconAnchor: [anchor, anchor],
    popupAnchor: [0, -anchor],
  })
}

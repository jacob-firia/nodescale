// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { ICON_SIZE, GLYPH_MIN_SIZE, STATUS_COLORS } from './site-map.constants'
import type { DeviceKindMarkerShape } from '@iot/web-platform'

import type {
  MarkerStatus,
  NodeMarkerState,
  NodeStatusDomain,
  NodeIconData,
} from '../../../entities/node/model/node-icons.types'

// ---------------------------------------------------------------------------
// Status mapping
// ---------------------------------------------------------------------------

/** Status to CSS class mapping */
const STATUS_CLASSES: Record<MarkerStatus, string> = {
  alarm: 'alarm',
  rtn: 'rtn',
  acknowledged: 'acknowledged',
  normal: 'normal',
  online: 'online',
  offline: 'offline',
  pending: 'pending',
  outOfService: 'out-of-service',
}

// ---------------------------------------------------------------------------
// SVG rendering helpers
// ---------------------------------------------------------------------------

/**
 * Build the marker outline for the resolved kind's shape. A device with no
 * resolved marker draws a circle — the same outline the unresolved case has
 * always drawn, now reached by absence rather than by falling off the end of a
 * role ladder.
 */
function renderShape(
  size: number,
  shape: DeviceKindMarkerShape,
  fillColor: string,
  isSelected: boolean
): string {
  const strokeWidth = isSelected ? 3 : 2
  const borderColor = isSelected ? '#228BE6' : '#FFFFFF'
  const inset = strokeWidth / 2 + 1
  const half = size / 2

  switch (shape) {
    case 'rounded-square': {
      const rx = size * 0.2
      return `<rect x="${inset}" y="${inset}" width="${size - inset * 2}" height="${size - inset * 2}" rx="${rx}" fill="${fillColor}" stroke="${borderColor}" stroke-width="${strokeWidth}"/>`
    }
    case 'diamond': {
      const d = half - inset
      return `<polygon points="${half},${inset} ${half + d},${half} ${half},${size - inset} ${inset},${half}" fill="${fillColor}" stroke="${borderColor}" stroke-width="${strokeWidth}" stroke-linejoin="round"/>`
    }
    case 'circle':
      return `<circle cx="${half}" cy="${half}" r="${half - inset}" fill="${fillColor}" stroke="${borderColor}" stroke-width="${strokeWidth}"/>`
  }
}

/**
 * Centre the resolved kind's glyph inside the shape. The glyph is authored in a
 * 0 0 24 24 viewBox, so it is translated and scaled to the marker's size.
 */
function renderGlyph(size: number, glyphPaths: string): string {
  const iconSize = size * 0.45
  const offset = (size - iconSize) / 2
  const scale = iconSize / 24

  return `<g transform="translate(${offset}, ${offset}) scale(${scale})" stroke="white" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round">${glyphPaths}</g>`
}

/** The label's font size and the gap between it and the marker, in px. */
export const LABEL_FONT_SIZE = 11
export const LABEL_GAP = 4

/** Text made safe to put inside SVG markup: a device's name is the user's. */
function escapeXml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

/**
 * Render the device name label under the icon, or above it where the map's
 * label placement moved it.
 * White stroke halo (paint-order="stroke") ensures legibility on any map tile.
 */
function renderLabel(
  size: number,
  name: string,
  placement: 'below' | 'above'
): string {
  const cx = size / 2
  const position =
    placement === 'above'
      ? `y="${-LABEL_GAP}" dominant-baseline="text-after-edge"`
      : `y="${size + LABEL_GAP}" dominant-baseline="hanging"`
  return `<text x="${cx}" ${position} text-anchor="middle" fill="#111827" stroke="white" stroke-width="3" paint-order="stroke" font-size="${LABEL_FONT_SIZE}" font-weight="600" font-family="Inter, sans-serif">${escapeXml(name)}</text>`
}

/**
 * Generate the complete SVG markup for a node icon.
 */
export function renderNodeSvg(
  size: number,
  status: MarkerStatus,
  isSelected: boolean,
  data: NodeIconData,
  colorOverride?: string
): string {
  // An optional caller-supplied fill (colorOverride) bypasses the safety status
  // palette entirely; when omitted (the default) the marker uses its status colour.
  const fillColor = colorOverride ?? STATUS_COLORS[status].bg

  // Dot mode short-circuits the kind's shape deliberately. At 16 px a rounded
  // square and a circle are the same smudge, so a shape that claims to name a
  // kind says nothing and costs the reader a glance — colour carries the
  // status on its own instead.
  const shape = renderShape(
    size,
    data.isDotMode === true ? 'circle' : (data.marker?.shape ?? 'circle'),
    fillColor,
    isSelected
  )
  const deviceIcon =
    size >= GLYPH_MIN_SIZE && data.marker
      ? renderGlyph(size, data.marker.glyphPaths)
      : ''
  const label =
    data.showLabel === true && data.name
      ? renderLabel(size, data.name, data.labelPlacement ?? 'below')
      : ''

  return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" overflow="visible" xmlns="http://www.w3.org/2000/svg">${shape}${deviceIcon}${label}</svg>`
}

/**
 * Generate corner brackets HTML for editing mode.
 */
export function getCornerBracketsHtml(size: number): string {
  const bracketSize = size * 0.2
  return `
    <div class="corner-brackets">
      <span class="bracket top-left" style="--bracket-size: ${bracketSize}px;"></span>
      <span class="bracket top-right" style="--bracket-size: ${bracketSize}px;"></span>
      <span class="bracket bottom-left" style="--bracket-size: ${bracketSize}px;"></span>
      <span class="bracket bottom-right" style="--bracket-size: ${bracketSize}px;"></span>
    </div>
  `
}

/**
 * Generate drag indicator HTML for repositioning.
 */
export function getDragIndicatorHtml(): string {
  return `
    <div class="drag-indicator-wrapper">
      <span class="drag-indicator">\u22ee\u22ee</span>
    </div>
  `
}

/**
 * Gateway SVG icon — hexagon with router design.
 *
 * Sized by the caller because at 108 px it covers the markers nearest the
 * apex, which in a pyramid layout is where the rows are densest.
 */
export function renderGatewaySvg(size: number): string {
  return GATEWAY_SVG.replace(
    /width="\d+" height="\d+"/,
    `width="${size}" height="${size}"`
  )
}

export const GATEWAY_SVG = `
  <svg viewBox="0 0 100 100" xmlns="http://www.w3.org/2000/svg" width="108" height="108">
    <defs>
      <filter id="gateway-shadow" x="-50%" y="-50%" width="200%" height="200%">
        <feDropShadow dx="0" dy="2" stdDeviation="4" flood-opacity="0.2"/>
      </filter>
    </defs>
    <path d="M 50 17 L 78 33.5 L 78 66.5 L 50 83 L 22 66.5 L 22 33.5 Z"
          fill="none" stroke="rgba(0, 0, 0, 0.3)" stroke-width="10" stroke-linejoin="round"/>
    <path d="M 50 17 L 78 33.5 L 78 66.5 L 50 83 L 22 66.5 L 22 33.5 Z"
          fill="var(--mantine-color-blue-6)" stroke="var(--mantine-color-white)" stroke-width="4" stroke-linejoin="round"
          filter="url(#gateway-shadow)"/>
    <rect x="35" y="49" width="30" height="10" rx="2" fill="var(--mantine-color-white)"/>
    <circle cx="40" cy="54" r="1.5" fill="var(--mantine-color-blue-6)"/>
    <circle cx="46" cy="54" r="1.5" fill="var(--mantine-color-blue-6)"/>
    <circle cx="52" cy="54" r="1.5" fill="var(--mantine-color-blue-6)"/>
    <path d="M 42 49 L 42 42 M 58 49 L 58 42" stroke="var(--mantine-color-white)" stroke-width="2" stroke-linecap="round"/>
    <path d="M 38 40 Q 42 36 46 40 M 54 40 Q 58 36 62 40"
          stroke="var(--mantine-color-white)" stroke-width="1.5" fill="none" opacity="0.9"/>
    <path d="M 36 38 Q 42 32 48 38 M 52 38 Q 58 32 64 38"
          stroke="var(--mantine-color-white)" stroke-width="1.5" fill="none" opacity="0.7"/>
  </svg>
`

// ---------------------------------------------------------------------------
// Marker state calculation
// ---------------------------------------------------------------------------

/**
 * Map node status to marker display status.
 *
 * A device the operator took out of service is drawn as that first, whatever
 * its alarms or connectivity: the site's alarm counts leave it out (the
 * gateway's alarm scope), so a red dot for it would be an alarm the legend
 * counts and no alarm list shows. Its alarms stay on its own device page.
 */
export function getMarkerStatus(
  nodeStatus: NodeStatusDomain,
  online: boolean,
  inService: boolean
): MarkerStatus {
  if (!inService) return 'outOfService'
  if (!online) return 'offline'
  switch (nodeStatus) {
    case 'alarm':
      return 'alarm'
    case 'rtn':
      return 'rtn'
    case 'acknowledged':
      return 'acknowledged'
    case 'normal':
      return 'normal'
    case 'pending':
      return 'pending'
    default:
      return 'online'
  }
}

/**
 * Whether a marker should actually draw as a dot.
 *
 * Its own function so the precedence is assertable rather than living as a
 * `&&` inside a component: overlay positioning wins, because the operator is
 * dragging a site plan under the markers and needs the plan visible more than
 * they need the fleet readable. Dot mode resumes the moment they are done.
 */
export function isDotModeActive(
  dotModeEnabled: boolean,
  isOverlayMode: boolean
): boolean {
  return dotModeEnabled && !isOverlayMode
}

/**
 * Calculate marker state based on node and map state.
 */
export function getNodeMarkerState(
  status: MarkerStatus,
  isSelected: boolean,
  isHighlighted: boolean,
  isBeingRepositioned: boolean,
  isOtherRepositioning: boolean,
  isOverlayMode: boolean,
  isDotMode = false
): NodeMarkerState {
  // Overlay mode wins the size argument when both are on: the operator is
  // dragging a site plan under the markers and needs to see the plan. Dot
  // mode is a reading mode and can wait until they are done.
  let size: number = isOverlayMode
    ? ICON_SIZE.OVERLAY_NORMAL
    : isDotMode
      ? ICON_SIZE.DOT_NORMAL
      : ICON_SIZE.NORMAL
  const cssClasses: string[] = ['node-icon']

  cssClasses.push(STATUS_CLASSES[status])

  if (isDotMode && !isOverlayMode) {
    cssClasses.push('dot-mode')
  }

  if (isSelected) {
    size = isOverlayMode
      ? ICON_SIZE.OVERLAY_SELECTED
      : isDotMode
        ? ICON_SIZE.DOT_SELECTED
        : ICON_SIZE.SELECTED
    cssClasses.push('selected')
  }

  if (isBeingRepositioned) {
    cssClasses.push('editing-mode')
  }

  if (isOtherRepositioning) {
    cssClasses.push('deemphasized')
  }

  if (isHighlighted) {
    cssClasses.push('navigation-highlight')
  }

  // Dot mode deliberately does not appear here. Small and faded is how the
  // overlay says "you cannot touch these right now"; dot mode is the opposite
  // claim — small so you can see all of them, and fully live so you can click
  // any one. Tying the two together is what made dots unclickable before.
  let opacity = 1
  if (isOverlayMode) {
    opacity = 0.3
  } else if (isOtherRepositioning) {
    opacity = 0.4
  }

  let zIndexOffset = 0
  if (isBeingRepositioned) {
    zIndexOffset = 1200
  } else if (isSelected) {
    zIndexOffset = 1100
  }

  return {
    size,
    cssClasses: cssClasses.join(' '),
    isSelected,
    isEditing: isBeingRepositioned,
    isDeemphasized: isOtherRepositioning,
    opacity,
    zIndexOffset,
  }
}

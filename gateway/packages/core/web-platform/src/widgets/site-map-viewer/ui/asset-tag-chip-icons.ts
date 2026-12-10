// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import L from 'leaflet'

import {
  assetTagTypePresentation,
  type AssetTagType,
} from '../../../entities/asset-tag/model/tag-type-presentation'

import styles from './asset-tag-chip.module.css'

/**
 * Asset-tag chip DivIcon factories — both confidence levels share the same
 * chip + Tabler IconTag glyph. Starting with Feature 5 the chip is colored
 * by the tag's commissioned type; uncommissioned tags use neutral grey.
 *
 * Glyph centering math: the IconTag visual bounding box is
 * `(3, 6)–(15.4, 18.4)`, visual center `(9.2, 12.2)`. After `scale(0.67)`
 * the translate works out to `(-6.2, -8.2)`.
 *
 * Icon instances are cached in a Map keyed by `"${confidence}:${type}"` so
 * re-renders return the same Leaflet DivIcon object for the same input.
 */

const ICON_SIZE_PX = 40

/** Derive fill (20 % opacity hex) and stroke from the palette color. */
function chipColors(commissionedType: AssetTagType | null): {
  fill: string
  stroke: string
} {
  const { color } = assetTagTypePresentation(commissionedType)
  // Append '33' (hex 51 = 20 % of 255) for the fill alpha; full color for stroke.
  return { fill: `${color}33`, stroke: color }
}

function buildChipSvgInner(chipColor: AssetTagType | null): string {
  const { fill, stroke } = chipColors(chipColor)
  return `
    <circle cx="0" cy="0" r="14" class="${styles.chip}" style="fill: ${fill}; stroke: ${stroke};"></circle>
    <g transform="translate(-6.2,-8.2) scale(0.67)" class="${styles.glyph}">
      <path d="M7.859 6h-2.834a2.025 2.025 0 0 0 -2.025 2.025v2.834c0 .537 .213 1.052 .593 1.432l6.116 6.116a2.025 2.025 0 0 0 2.864 0l2.834 -2.834a2.025 2.025 0 0 0 0 -2.864l-6.116 -6.116a2.025 2.025 0 0 0 -1.432 -.593z"></path>
      <circle cx="6" cy="9" r="0.7" class="${styles['glyph-dot']}"></circle>
    </g>
  `
}

function buildSingleAnchorBadge(): string {
  return `
    <g transform="translate(9,-9)">
      <circle cx="0" cy="0" r="6.5" class="${styles['badge-bg']}"></circle>
      <circle cx="0" cy="0" r="4.6" class="${styles['badge-ring']}"></circle>
    </g>
  `
}

function buildIconHtml(inner: string, extra: string): string {
  return `
    <div class="${styles.wrapper}">
      <svg viewBox="-20 -20 40 40" aria-hidden="true">
        ${inner}
        ${extra}
      </svg>
    </div>
  `.trim()
}

function cacheKey(
  confidence: 'triangulated' | 'single_anchor',
  commissionedType: AssetTagType | null
): string {
  return `${confidence}:${commissionedType ?? 'uncommissioned'}`
}

const iconCache = new Map<string, L.DivIcon>()

export function getSingleAnchorTagDivIcon(
  commissionedType?: AssetTagType | null
): L.DivIcon {
  const type = commissionedType ?? null
  const key = cacheKey('single_anchor', type)
  const cached = iconCache.get(key)
  if (cached) return cached
  const icon = L.divIcon({
    html: buildIconHtml(buildChipSvgInner(type), buildSingleAnchorBadge()),
    className: '',
    iconSize: [ICON_SIZE_PX, ICON_SIZE_PX],
    iconAnchor: [ICON_SIZE_PX / 2, ICON_SIZE_PX / 2],
  })
  iconCache.set(key, icon)
  return icon
}

export function getTriangulatedTagDivIcon(
  commissionedType?: AssetTagType | null
): L.DivIcon {
  const type = commissionedType ?? null
  const key = cacheKey('triangulated', type)
  const cached = iconCache.get(key)
  if (cached) return cached
  const icon = L.divIcon({
    html: buildIconHtml(buildChipSvgInner(type), ''),
    className: '',
    iconSize: [ICON_SIZE_PX, ICON_SIZE_PX],
    iconAnchor: [ICON_SIZE_PX / 2, ICON_SIZE_PX / 2],
  })
  iconCache.set(key, icon)
  return icon
}

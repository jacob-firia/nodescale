// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Site Map Constants
 *
 * Centralized constants to avoid magic numbers throughout the codebase.
 */
import type { MarkerStatus } from '../../../entities/node/model/node-icons.types'

export const MAP_DEFAULTS = {
  INITIAL_ZOOM: 17,
  MIN_ZOOM: 3,
  /**
   * Two past 19 so a single row of units fills the screen. Tiles stop
   * at 19 (`TILE_MAX_NATIVE_ZOOM`); Leaflet upscales the last real tile beyond
   * that, which is blurry but true — the positions stay correct, and being
   * able to separate two adjacent rows matters more than crisp imagery.
   */
  MAX_ZOOM: 21,
  DETAIL_ZOOM: 19,
  GATEWAY_ZOOM: 16,
  /**
   * Half a zoom level per step. A whole field and a single row of units sit
   * barely one zoom level apart, so at whole-level steps there
   * is no stop between them at all — every click from the fleet view overshoots
   * the range the operator was reaching for. Half-levels put a stop inside it.
   */
  ZOOM_DELTA: 0.5,
  ZOOM_SNAP: 0.5,
} as const

/** The deepest zoom the tile provider actually has imagery for. */
export const TILE_MAX_NATIVE_ZOOM = 19

export const OVERLAY_DEFAULTS = {
  INITIAL_OPACITY: 70,
  MIN_OPACITY: 0,
  MAX_OPACITY: 100,
} as const

export const TIMING = {
  HIGHLIGHT_DURATION_MS: 3000,
  /**
   * The markers carry each device's alarm and offline colour, so they poll
   * at the node-list cadence the rest of the app uses. At 30 s a device
   * that went offline would stay green on the map for half a minute after
   * the asset table beside it had turned grey.
   */
  NODE_REFETCH_INTERVAL_MS: 5000,
  /**
   * The mesh links change only when a node re-parents, and the gateway walks
   * every node to build them, so they keep the slower clock.
   */
  TOPOLOGY_REFETCH_INTERVAL_MS: 30000,
} as const

export const Z_INDEX = {
  OVERLAY_IMAGE: 400,
  MESH_OVERLAY: 450,
  GATEWAY_MARKER: 500,
  ASSET_TAG_MARKER: 900,
  NODE_MARKER: 1000,
  SELECTED_MARKER: 1100,
  HIGHLIGHTED_MARKER: 1200,
  REPOSITIONING_MARKER: 1500,
  OVERLAY_HANDLE: 2000,
} as const

/** Icon sizes for different states */
export const ICON_SIZE = {
  NORMAL: 44,
  SELECTED: 48,
  OVERLAY_NORMAL: 16,
  OVERLAY_SELECTED: 18,
  /**
   * Dot mode. Same 16 px the overlay uses, but that is the only
   * thing the two states share: dots stay fully opaque and clickable, while
   * overlay mode dims and disables them because the map is being dragged
   * under the markers at that moment.
   */
  DOT_NORMAL: 16,
  DOT_SELECTED: 22,
} as const

/**
 * Gateway marker size, in px. It renders at 108 normally — which at a hundred
 * nodes covers the markers nearest the apex — so dot mode shrinks it to
 * roughly twice a dot rather than six times one.
 */
export const GATEWAY_ICON_SIZE = { NORMAL: 108, DOT: 34 } as const

/** Zoom level threshold for showing detailed icon info (badges, temp labels) */
export const DETAIL_ZOOM_THRESHOLD = 16

/** Minimum icon size (px) at which the device-type glyph is rendered.
 *  Overlay icons (16–18px) are too small to show meaningful glyphs. */
export const GLYPH_MIN_SIZE = 24

/** Status color hex values (match Mantine theme thermal colors) */
export const STATUS_COLORS: Record<MarkerStatus, { bg: string; text: string }> =
  {
    alarm: { bg: '#DC2626', text: '#FFFFFF' },
    rtn: { bg: '#CA8A04', text: '#FFFFFF' }, // ISA-18.2: yellow-gold (alarm gone, not yet acknowledged)
    acknowledged: { bg: '#EA580C', text: '#FFFFFF' }, // ISA-18.2: orange (alarm gone, operator has acted)
    normal: { bg: '#15803D', text: '#FFFFFF' }, // ISA-101: quiet green (muted, not visually loud)
    online: { bg: '#15803D', text: '#FFFFFF' }, // ISA-101: quiet green (muted, not visually loud)
    offline: { bg: '#6B7280', text: '#FFFFFF' },
    pending: { bg: '#228BE6', text: '#FFFFFF' },
    // Lighter than offline: a parked row is not a fault, and must not read
    // as the alarm or offline it was taken out of service to stop counting.
    outOfService: { bg: '#CBD5E1', text: '#1F2937' },
  }

/**
 * Path options for the dashed sky-blue affiliation Polyline that
 * connects each single-anchor tag to its anchor node.
 */
export const SINGLE_ANCHOR_AFFILIATION_PATH_OPTIONS = {
  color: '#0EA5E9',
  weight: 1,
  opacity: 0.45,
  dashArray: '2 3',
} as const

/**
 * Pixel radius of the single-anchor tag chip (the circular background
 * the IconTag glyph sits inside). Drives both the DivIcon size and the
 * Polyline endpoint offset.
 */
export const SINGLE_ANCHOR_TAG_CHIP_RADIUS_PX = 14

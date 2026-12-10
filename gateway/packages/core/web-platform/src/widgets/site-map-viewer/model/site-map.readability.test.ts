// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Readability of a large fleet on the site map.
 *
 * Dot mode exists because full-size icons overlap when a whole fleet is in
 * view. That is a geometric statement, so it gets a geometric test: lay out the
 * e2e fleet frame's pyramid, frame it the way the fit-to-fleet control does, and
 * measure how far apart the nearest two devices land in pixels.
 *
 * The projection and fit-zoom below reimplement what Leaflet does internally
 * (spherical Mercator, `zoomSnap` flooring), so this tests the geometry of the
 * layout and the icon sizes, not the running map; the browser tests cover the
 * render. A change that widens `ICON_SIZE.DOT_NORMAL` or lowers `MAX_ZOOM` to
 * 19 fails here.
 *
 * Layout source: the e2e fleet frame, 14 rows, row r holding r+1 nodes, 105 in
 * all. The frame carries no coordinates, so the spacings below are assumed. The
 * assertions are crossover checks (icons collide, dots do not) rather than
 * pinned pixel counts, so other plausible spacings give the same results.
 */

import { describe, it, expect } from 'vitest'

import { toFleetFrameViewModel } from './site-map.presenters'
import type { MappableNode } from './site-map.presenters'
import {
  ICON_SIZE,
  MAP_DEFAULTS,
  TILE_MAX_NATIVE_ZOOM,
} from './site-map.constants'

// --- the frame -------------------------------------------------------------

/** `PYRAMID_ROWS` in `_fleet_frame.py`; rows 0..13 hold 1..14 nodes = 105. */
const PYRAMID_ROWS = 14
const FLEET_SIZE = (PYRAMID_ROWS * (PYRAMID_ROWS + 1)) / 2

/** Assumed spacing: 7 m between rows, 5 m between nodes in a row. */
const ROW_PITCH_M = 7
const NODE_PITCH_M = 5

const ORIGIN = { lat: 40.0, lng: -40.0 } // a synthetic origin
const M_PER_DEG_LAT = 111_320

function metersToLatDeg(m: number): number {
  return m / M_PER_DEG_LAT
}

function metersToLngDeg(m: number, atLat: number): number {
  return m / (M_PER_DEG_LAT * Math.cos((atLat * Math.PI) / 180))
}

function buildPyramid(): MappableNode[] {
  const nodes: MappableNode[] = []
  for (let row = 0; row < PYRAMID_ROWS; row++) {
    const count = row + 1
    for (let col = 0; col < count; col++) {
      // Centre each row on the origin longitude so the pyramid is symmetric.
      const offsetM = (col - (count - 1) / 2) * NODE_PITCH_M
      nodes.push({
        lat: ORIGIN.lat - metersToLatDeg(row * ROW_PITCH_M),
        lng: ORIGIN.lng + metersToLngDeg(offsetM, ORIGIN.lat),
        online: true,
        nodeStatus: 'normal',
        inService: true,
      })
    }
  }
  return nodes
}

// --- the projection --------------------------------------------------------

const TILE_SIZE = 256

/** Spherical Mercator, in world pixels at the given zoom (Leaflet's EPSG3857). */
function project(
  lat: number,
  lng: number,
  zoom: number
): { x: number; y: number } {
  const scale = TILE_SIZE * 2 ** zoom
  const sin = Math.sin((lat * Math.PI) / 180)
  return {
    x: scale * (0.5 + lng / 360),
    y: scale * (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)),
  }
}

/**
 * The zoom Leaflet picks for `map.fitBounds(bounds, { padding })`: the largest
 * zoom whose projected box fits the padded viewport, floored to `zoomSnap` and
 * capped at `maxZoom`.
 */
function boundsZoom(
  bounds: [[number, number], [number, number]],
  viewport: { width: number; height: number },
  paddingPx: number
): number {
  const [[south, west], [north, east]] = bounds
  const usableW = viewport.width - paddingPx * 2
  const usableH = viewport.height - paddingPx * 2

  // Measure at zoom 0, then solve for the scale factor that fits.
  const nw = project(north, west, 0)
  const se = project(south, east, 0)
  const boxW = Math.max(Math.abs(se.x - nw.x), 1e-9)
  const boxH = Math.max(Math.abs(se.y - nw.y), 1e-9)

  const raw = Math.log2(Math.min(usableW / boxW, usableH / boxH))
  const snapped =
    Math.floor(raw / MAP_DEFAULTS.ZOOM_SNAP) * MAP_DEFAULTS.ZOOM_SNAP
  return Math.min(snapped, MAP_DEFAULTS.MAX_ZOOM)
}

function minPairSeparationPx(
  nodes: readonly MappableNode[],
  zoom: number
): number {
  const pts = nodes.map(n => project(n.lat!, n.lng!, zoom))
  let min = Infinity
  for (let i = 0; i < pts.length; i++) {
    for (let j = i + 1; j < pts.length; j++) {
      const dx = pts[i]!.x - pts[j]!.x
      const dy = pts[i]!.y - pts[j]!.y
      min = Math.min(min, Math.hypot(dx, dy))
    }
  }
  return min
}

// The 50 px the map events handler passes to `fitBounds`.
const FIT_PADDING_PX = 50
const LAPTOP = { width: 1440, height: 900 }
const PHONE = { width: 390, height: 720 }

// --- the claims ------------------------------------------------------------

describe('large-fleet readability', () => {
  const fleet = buildPyramid()

  it('lays out the frame the fixture describes', () => {
    expect(fleet).toHaveLength(FLEET_SIZE)
    expect(FLEET_SIZE).toBe(105)
  })

  it('frames the whole fleet without wasting the screen on padding', () => {
    const frame = toFleetFrameViewModel(fleet)
    const [[south, west], [north, east]] = frame.bounds!
    const heightM = (north - south) * M_PER_DEG_LAT
    // 13 gaps of 7 m, and no floor applied because the fleet is bigger than it.
    expect(heightM).toBeCloseTo((PYRAMID_ROWS - 1) * ROW_PITCH_M, 1)
    expect(east).toBeGreaterThan(west)
  })

  it('collides at full icon size', () => {
    const frame = toFleetFrameViewModel(fleet)
    const zoom = boundsZoom(frame.bounds!, LAPTOP, FIT_PADDING_PX)
    const sep = minPairSeparationPx(fleet, zoom)
    expect(sep).toBeLessThan(ICON_SIZE.NORMAL)
  })

  it('separates at dot size', () => {
    const frame = toFleetFrameViewModel(fleet)
    const zoom = boundsZoom(frame.bounds!, LAPTOP, FIT_PADDING_PX)
    const sep = minPairSeparationPx(fleet, zoom)
    expect(sep).toBeGreaterThanOrEqual(ICON_SIZE.DOT_NORMAL)
  })

  it('on a phone, brings the whole fleet from unusable to nearly separated', () => {
    // A 390 px viewport cannot show 105 separated dots and this does not
    // pretend otherwise: at full-fleet fit the nearest pair lands about 90% of
    // a dot diameter apart, so dots touch. That is still the difference
    // between a readable smear of colour and a solid blob — full-size icons
    // overlap by more than half their width at the same zoom. Reading an
    // individual device on a phone means zooming in, which dot mode does not
    // take away.
    const frame = toFleetFrameViewModel(fleet)
    const zoom = boundsZoom(frame.bounds!, PHONE, FIT_PADDING_PX)
    const sep = minPairSeparationPx(fleet, zoom)

    expect(sep / ICON_SIZE.DOT_NORMAL).toBeGreaterThan(0.85)
    expect(sep / ICON_SIZE.NORMAL).toBeLessThan(0.5)
  })

  it('keeps a selected dot from swallowing its neighbours', () => {
    const frame = toFleetFrameViewModel(fleet)
    const zoom = boundsZoom(frame.bounds!, LAPTOP, FIT_PADDING_PX)
    const sep = minPairSeparationPx(fleet, zoom)
    expect(sep).toBeGreaterThanOrEqual(ICON_SIZE.DOT_SELECTED)
  })

  it('separates a single row at full icon size only above zoom 19', () => {
    // Why the ceiling is above 19: an operator zooming in on one row can get
    // far enough that its markers stop touching, which at 19 they do not.
    const row: MappableNode[] = Array.from({ length: 14 }, (_, col) => ({
      lat: ORIGIN.lat,
      lng: ORIGIN.lng + metersToLngDeg(col * NODE_PITCH_M, ORIGIN.lat),
      online: true,
      nodeStatus: 'normal',
      inService: true,
    }))

    expect(minPairSeparationPx(row, TILE_MAX_NATIVE_ZOOM)).toBeLessThan(
      ICON_SIZE.NORMAL
    )
    expect(minPairSeparationPx(row, MAP_DEFAULTS.MAX_ZOOM)).toBeGreaterThan(
      ICON_SIZE.NORMAL
    )
  })

  it('lets a fitted row be zoomed further, rather than landing at the ceiling', () => {
    // A row has no latitude extent, so the fit is governed by the minimum-span
    // floor and lands short of maxZoom. That is the point: the fit gives a
    // sensible starting frame and leaves headroom to zoom in from there.
    const row: MappableNode[] = Array.from({ length: 14 }, (_, col) => ({
      lat: ORIGIN.lat,
      lng: ORIGIN.lng + metersToLngDeg(col * NODE_PITCH_M, ORIGIN.lat),
      online: true,
      nodeStatus: 'normal',
      inService: true,
    }))
    const frame = toFleetFrameViewModel(row)
    const zoom = boundsZoom(frame.bounds!, LAPTOP, FIT_PADDING_PX)

    expect(zoom).toBeGreaterThan(TILE_MAX_NATIVE_ZOOM)
    expect(zoom).toBeLessThan(MAP_DEFAULTS.MAX_ZOOM)
  })

  it('puts a stop between whole-fleet and maximum zoom', () => {
    // Why the zoom step is half a level, measured rather than asserted.
    // A 105-node fleet fits at one zoom and the ceiling is barely a level
    // above it, so at whole-level steps there is *nothing* in between: every
    // click from the fleet view overshoots straight past the range an operator
    // wants. Half-levels put a stop inside it.
    const frame = toFleetFrameViewModel(fleet)
    const fleetZoom = boundsZoom(frame.bounds!, LAPTOP, FIT_PADDING_PX)
    const span = MAP_DEFAULTS.MAX_ZOOM - fleetZoom

    expect(span).toBeGreaterThan(0)
    expect(span).toBeLessThan(2)
    // Whole levels: no intermediate stop. Half levels: at least one.
    expect(Math.ceil(span / 1) - 1).toBe(0)
    expect(
      Math.ceil(span / MAP_DEFAULTS.ZOOM_DELTA) - 1
    ).toBeGreaterThanOrEqual(1)
  })
})

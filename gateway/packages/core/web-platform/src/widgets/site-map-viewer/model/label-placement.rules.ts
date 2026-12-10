// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Where each marker's name goes: under the marker, or above it.
 *
 * A name sits under its marker unless, there, it would come within
 * `LABEL_CLEARANCE` px of a name already placed or a map control, or run
 * into another marker; then it goes above, provided it keeps `ROW_CLEARANCE` px from the
 * names of the rows above, so that two rows' names never read as one line.
 * Markers are taken a row at a time from the top,
 * and right to left within a row, so of two neighbours whose names would touch,
 * the right one keeps the place under its marker and the left one moves up.
 * When a name fits neither place, it stays under its marker: a name that
 * overlaps still reads better where the eye expects it than one that jumps.
 *
 * Pure geometry in container pixels: the caller projects the markers, measures
 * the names and reads the controls' boxes.
 */

/** A box in container pixels. */
export interface Box {
  readonly left: number
  readonly top: number
  readonly right: number
  readonly bottom: number
}

export interface LabelledMarker {
  readonly id: string
  /** The marker's centre. */
  readonly x: number
  readonly y: number
  /** The name's width at the label's font. */
  readonly labelWidth: number
}

export type LabelPlacement = 'below' | 'above'

export interface LabelLayout {
  /** The marker's drawn size (its width and height). */
  readonly markerSize: number
  /** The label's line height. */
  readonly labelHeight: number
  /** The gap between the marker's edge and its label. */
  readonly labelGap: number
  /** Boxes a label must keep clear of, besides markers and labels: the map controls. */
  readonly obstacles?: readonly Box[]
}

/** How close a label may come to anything else before it moves. */
export const LABEL_CLEARANCE = 8

/** How close a name moved above its marker may come to the names of the rows above. */
export const ROW_CLEARANCE = 20

/** The label's box when it sits on the given side of its marker. */
export function labelBox(
  m: LabelledMarker,
  side: LabelPlacement,
  layout: LabelLayout
): Box {
  const half = layout.markerSize / 2
  const left = m.x - m.labelWidth / 2
  const right = m.x + m.labelWidth / 2
  if (side === 'below') {
    const top = m.y + half + layout.labelGap
    return { left, right, top, bottom: top + layout.labelHeight }
  }
  const bottom = m.y - half - layout.labelGap
  return { left, right, top: bottom - layout.labelHeight, bottom }
}

function markerBox(m: LabelledMarker, size: number): Box {
  const half = size / 2
  return {
    left: m.x - half,
    right: m.x + half,
    top: m.y - half,
    bottom: m.y + half,
  }
}

/** True when the boxes come within `gap` px of each other. */
function near(a: Box, b: Box, gap: number): boolean {
  return (
    a.left < b.right + gap &&
    b.left < a.right + gap &&
    a.top < b.bottom + gap &&
    b.top < a.bottom + gap
  )
}

/**
 * Markers in reading order for placement: rows from the top (a marker within
 * half a marker's height of the row's first marker shares its row), right to
 * left within a row.
 */
function placementRows(
  markers: readonly LabelledMarker[],
  size: number
): LabelledMarker[][] {
  const byY = [...markers].sort((a, b) => a.y - b.y || b.x - a.x)
  const rows: LabelledMarker[][] = []
  for (const m of byY) {
    const row = rows[rows.length - 1]
    const first = row?.[0]
    if (row && first && Math.abs(m.y - first.y) <= size / 2) row.push(m)
    else rows.push([m])
  }
  return rows.map(row => row.sort((a, b) => b.x - a.x))
}

export function placeLabels(
  markers: readonly LabelledMarker[],
  layout: LabelLayout
): ReadonlyMap<string, LabelPlacement> {
  const placements = new Map<string, LabelPlacement>()
  const placedAbove: Box[] = [] // the names of the rows already done
  const controls = layout.obstacles ?? []

  const clear = (
    box: Box,
    self: LabelledMarker,
    inRow: readonly Box[],
    rowGap: number
  ): boolean =>
    !markers.some(
      other =>
        other.id !== self.id &&
        // A marker only blocks a name that runs into it: a name may pass
        // beside a neighbour's marker, which is how a crowded row's names
        // take turns above and below.
        near(box, markerBox(other, layout.markerSize), 0)
    ) &&
    !inRow.some(p => near(box, p, LABEL_CLEARANCE)) &&
    !placedAbove.some(p => near(box, p, rowGap)) &&
    !controls.some(c => near(box, c, LABEL_CLEARANCE))

  for (const row of placementRows(markers, layout.markerSize)) {
    const inRow: Box[] = []
    for (const m of row) {
      const below = labelBox(m, 'below', layout)
      const above = labelBox(m, 'above', layout)
      const side: LabelPlacement =
        !clear(below, m, inRow, LABEL_CLEARANCE) &&
        clear(above, m, inRow, ROW_CLEARANCE)
          ? 'above'
          : 'below'
      placements.set(m.id, side)
      inRow.push(side === 'above' ? above : below)
    }
    placedAbove.push(...inRow)
  }
  return placements
}

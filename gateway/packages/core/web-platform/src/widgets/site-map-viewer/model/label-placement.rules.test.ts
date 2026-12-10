// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, expect, it } from 'vitest'
import {
  LABEL_CLEARANCE,
  ROW_CLEARANCE,
  labelBox,
  placeLabels,
  type LabelLayout,
  type LabelledMarker,
} from './label-placement.rules'

const LAYOUT: LabelLayout = { markerSize: 44, labelHeight: 13, labelGap: 4 }

const at = (
  id: string,
  x: number,
  y: number,
  labelWidth = 60
): LabelledMarker => ({ id, x, y, labelWidth })

describe('placeLabels', () => {
  it('puts every name under its marker when none would touch', () => {
    const placements = placeLabels(
      [at('a', 100, 100), at('b', 200, 100), at('c', 150, 250)],
      LAYOUT
    )
    expect([...placements.values()]).toEqual(['below', 'below', 'below'])
  })

  it('moves the left of two touching names above its marker', () => {
    // 75 px apart with 85 px names: under both markers they would overlap.
    const placements = placeLabels(
      [at('left', 150, 100, 85), at('right', 225, 100, 65)],
      LAYOUT
    )
    expect(placements.get('right')).toBe('below')
    expect(placements.get('left')).toBe('above')
  })

  it('alternates along a crowded row, starting from the right', () => {
    // The phone board's top row: four markers about 75 px apart.
    const placements = placeLabels(
      [
        at('server', 75, 210, 68),
        at('office', 150, 210, 85),
        at('aisle', 225, 210, 60),
        at('cold', 298, 210, 80),
      ],
      LAYOUT
    )
    expect(placements.get('cold')).toBe('below')
    expect(placements.get('aisle')).toBe('above')
    expect(placements.get('office')).toBe('below')
    expect(placements.get('server')).toBe('above')
  })

  it('alternates along a row packed tighter than its names', () => {
    // 60 px apart: a name above its marker passes beside the neighbours'.
    const placements = placeLabels(
      [
        at('a', 90, 300, 80),
        at('b', 150, 300, 90),
        at('c', 210, 300, 70),
      ],
      LAYOUT
    )
    expect([placements.get('c'), placements.get('b'), placements.get('a')]).toEqual(
      ['below', 'above', 'below']
    )
  })

  it('moves a name above when it would come within the clearance of a control', () => {
    const m = at('a', 100, 100)
    const below = labelBox(m, 'below', LAYOUT)
    const control = {
      left: below.left,
      right: below.right,
      top: below.bottom + LABEL_CLEARANCE - 1,
      bottom: below.bottom + 40,
    }
    const placements = placeLabels([m], { ...LAYOUT, obstacles: [control] })
    expect(placements.get('a')).toBe('above')
  })

  it('moves a name above when it would run into the marker under it', () => {
    const placements = placeLabels(
      [at('upper', 100, 100), at('lower', 100, 150)],
      LAYOUT
    )
    expect(placements.get('upper')).toBe('above')
  })

  it('keeps a name moved above its marker clear of the row above', () => {
    // Two touching names; the left one would go above, but there it comes
    // within ROW_CLEARANCE of a name in the row above, so it stays below.
    const upper = at('upper', 150, 40)
    const upperLabel = labelBox(upper, 'below', LAYOUT)
    const leftAbove = labelBox(at('left', 150, 0, 85), 'above', LAYOUT)
    // Put the lower row so its left name, above, sits 15 px under the upper name.
    const y = upperLabel.bottom + 15 - leftAbove.top
    const placements = placeLabels(
      [upper, at('left', 150, y, 85), at('right', 225, y, 65)],
      LAYOUT
    )
    expect(ROW_CLEARANCE - 15).toBeGreaterThan(0)
    expect(placements.get('left')).toBe('below')
  })

  it('keeps a name under its marker when above is no better', () => {
    // A marker boxed in above and below: the name stays where it is expected.
    const placements = placeLabels(
      [at('top', 100, 50), at('middle', 100, 100), at('bottom', 100, 150)],
      LAYOUT
    )
    expect(placements.get('middle')).toBe('below')
  })
})

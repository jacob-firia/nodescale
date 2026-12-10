// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'

import {
  getMarkerStatus,
  getNodeMarkerState,
  renderNodeSvg,
  getCornerBracketsHtml,
  getDragIndicatorHtml,
  renderGatewaySvg,
  isDotModeActive,
} from './node-icons.rules'
import {
  ICON_SIZE,
  GATEWAY_ICON_SIZE,
  STATUS_COLORS,
} from './site-map.constants'

describe('getMarkerStatus', () => {
  it('returns offline when device is not online', () => {
    expect(getMarkerStatus('normal', false, true)).toBe('offline')
    expect(getMarkerStatus('alarm', false, true)).toBe('offline')
  })

  it('returns alarm for alarm status', () => {
    expect(getMarkerStatus('alarm', true, true)).toBe('alarm')
  })

  it('returns rtn for return-to-normal status', () => {
    expect(getMarkerStatus('rtn', true, true)).toBe('rtn')
  })

  it('returns acknowledged for acknowledged status', () => {
    expect(getMarkerStatus('acknowledged', true, true)).toBe('acknowledged')
  })

  it('returns normal for normal status', () => {
    expect(getMarkerStatus('normal', true, true)).toBe('normal')
  })

  it('returns pending for pending status', () => {
    expect(getMarkerStatus('pending', true, true)).toBe('pending')
  })

  it('returns online for online status', () => {
    expect(getMarkerStatus('online', true, true)).toBe('online')
  })

  it('returns outOfService for a device out of service, whatever else', () => {
    expect(getMarkerStatus('alarm', true, false)).toBe('outOfService')
    expect(getMarkerStatus('normal', false, false)).toBe('outOfService')
    expect(getMarkerStatus('alarm', true, true)).toBe('alarm')
  })
})

describe('getNodeMarkerState', () => {
  it('applies alarm CSS class to unacknowledged alarm icons', () => {
    const state = getNodeMarkerState(
      'alarm',
      false,
      false,
      false,
      false,
      false
    )
    expect(state.cssClasses).toContain('alarm')
  })

  it('returns correct size for normal state', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      false
    )
    expect(state.size).toBe(44)
  })

  it('returns correct size for selected state', () => {
    const state = getNodeMarkerState(
      'normal',
      true,
      false,
      false,
      false,
      false
    )
    expect(state.size).toBe(48)
  })

  it('returns correct overlay sizes', () => {
    const normal = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      true
    )
    expect(normal.size).toBe(16)

    const selected = getNodeMarkerState(
      'normal',
      true,
      false,
      false,
      false,
      true
    )
    expect(selected.size).toBe(18)
  })

  it('adds editing-mode class and sets zIndexOffset=1200 when being repositioned', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      true,
      false,
      false
    )
    expect(state.cssClasses).toContain('editing-mode')
    expect(state.isEditing).toBe(true)
    expect(state.zIndexOffset).toBe(1200)
  })

  it('adds deemphasized class and opacity=0.4 when another marker is being repositioned', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      true,
      false
    )
    expect(state.cssClasses).toContain('deemphasized')
    expect(state.isDeemphasized).toBe(true)
    expect(state.opacity).toBe(0.4)
  })

  it('adds navigation-highlight class when highlighted', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      true,
      false,
      false,
      false
    )
    expect(state.cssClasses).toContain('navigation-highlight')
  })

  it('sets opacity=0.3 in overlay mode', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      true
    )
    expect(state.opacity).toBe(0.3)
  })

  it('overlay mode opacity takes precedence over other-repositioning opacity', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      true,
      true
    )
    expect(state.opacity).toBe(0.3)
  })

  it('sets zIndexOffset=1100 for selected state without repositioning', () => {
    const state = getNodeMarkerState(
      'normal',
      true,
      false,
      false,
      false,
      false
    )
    expect(state.zIndexOffset).toBe(1100)
  })

  it('repositioning zIndexOffset takes precedence over selected', () => {
    const state = getNodeMarkerState(
      'normal',
      true,
      false,
      true,
      false,
      false
    )
    expect(state.zIndexOffset).toBe(1200)
  })

  it('sets zIndexOffset=0 for default state', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      false
    )
    expect(state.zIndexOffset).toBe(0)
  })

  it('sets opacity=1 for normal non-overlay state', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      false
    )
    expect(state.opacity).toBe(1)
  })

  it('always includes node-icon base class', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      false
    )
    expect(state.cssClasses).toContain('node-icon')
  })

  it('adds selected class for selected state', () => {
    const state = getNodeMarkerState(
      'normal',
      true,
      false,
      false,
      false,
      false
    )
    expect(state.cssClasses).toContain('selected')
    expect(state.isSelected).toBe(true)
  })
})

describe('renderNodeSvg', () => {
  // Geometry fixtures, not device kinds. The renderer draws whatever shape the
  // resolved kind contributed; which kind picks which outline is a pack concern
  // asserted in the owning pack's own map-marker test.
  const GLYPH = '<path d="M10 9l4 0" />'
  const CIRCLE = { shape: 'circle', glyphPaths: GLYPH } as const
  const SQUARE = { shape: 'rounded-square', glyphPaths: GLYPH } as const
  const DIAMOND = { shape: 'diamond', glyphPaths: GLYPH } as const

  it('renders a circle for the circle shape', () => {
    const svg = renderNodeSvg(44, 'normal', false, { marker: CIRCLE })
    expect(svg).toContain('<circle')
    expect(svg).not.toContain('<rect')
    expect(svg).not.toContain('<polygon')
  })

  it('renders a rect for the rounded-square shape', () => {
    const svg = renderNodeSvg(44, 'normal', false, { marker: SQUARE })
    expect(svg).toContain('<rect')
    expect(svg).not.toContain('<circle')
    expect(svg).not.toContain('<polygon')
  })

  it('renders a polygon for the diamond shape', () => {
    const svg = renderNodeSvg(44, 'normal', false, { marker: DIAMOND })
    expect(svg).toContain('<polygon')
    expect(svg).not.toContain('<circle')
    expect(svg).not.toContain('<rect')
  })

  it('falls back to a circle when no kind contributed a marker', () => {
    const svg = renderNodeSvg(44, 'normal', false, {})
    expect(svg).toContain('<circle')
    expect(svg).not.toContain('<rect')
    expect(svg).not.toContain('<polygon')
  })

  it('draws no glyph when no kind contributed a marker', () => {
    // The pre-slot ladder ended in an `else` that drew a thermometer, so an
    // unresolved device looked like a temperature sensor. Absence now draws a bare
    // outline, which is what "kind unknown" should look like.
    const svg = renderNodeSvg(44, 'normal', false, {})
    expect(svg).not.toContain('<g transform=')
  })

  it('includes correct svg dimensions', () => {
    const svg = renderNodeSvg(44, 'normal', false, { marker: CIRCLE })
    expect(svg).toContain('width="44"')
    expect(svg).toContain('height="44"')
  })

  it("renders the kind's glyph when size >= GLYPH_MIN_SIZE (24)", () => {
    const svg = renderNodeSvg(44, 'normal', false, { marker: CIRCLE })
    expect(svg).toContain('<g transform=')
    expect(svg).toContain(GLYPH)
  })

  it('omits device glyph when size < GLYPH_MIN_SIZE (icon too small)', () => {
    const svg = renderNodeSvg(16, 'normal', false, { marker: CIRCLE })
    expect(svg).not.toContain('<g transform=')
  })

  it('renders label when showLabel=true and name provided', () => {
    const svg = renderNodeSvg(44, 'normal', false, {
      marker: CIRCLE,
      showLabel: true,
      name: 'node-01',
    })
    expect(svg).toContain('<text')
    expect(svg).toContain('node-01')
  })

  it('omits label when showLabel=false', () => {
    const svg = renderNodeSvg(44, 'normal', false, {
      marker: CIRCLE,
      showLabel: false,
      name: 'node-01',
    })
    expect(svg).not.toContain('<text')
  })

  it('draws the label under the marker unless placement moved it above', () => {
    const below = renderNodeSvg(44, 'normal', false, {
      showLabel: true,
      name: 'node-01',
    })
    const above = renderNodeSvg(44, 'normal', false, {
      showLabel: true,
      name: 'node-01',
      labelPlacement: 'above',
    })
    expect(below).toContain('y="48" dominant-baseline="hanging"')
    expect(above).toContain('y="-4" dominant-baseline="text-after-edge"')
  })

  it('escapes a name, which the user typed, before it enters the markup', () => {
    const svg = renderNodeSvg(44, 'normal', false, {
      showLabel: true,
      name: 'Dock <A> & "B"',
    })
    expect(svg).toContain('Dock &lt;A&gt; &amp; &quot;B&quot;')
    expect(svg).not.toContain('<A>')
  })

  it('omits label when name is not provided', () => {
    const svg = renderNodeSvg(44, 'normal', false, {
      marker: CIRCLE,
      showLabel: true,
    })
    expect(svg).not.toContain('<text')
  })

  it('uses thicker border stroke for selected state', () => {
    const selected = renderNodeSvg(44, 'normal', true, { marker: CIRCLE })
    const normal = renderNodeSvg(44, 'normal', false, { marker: CIRCLE })
    expect(selected).toContain('stroke-width="3"')
    expect(normal).toContain('stroke-width="2"')
  })

  it('uses the correct fill color for the status', () => {
    const alarm = renderNodeSvg(44, 'alarm', false, { marker: CIRCLE })
    expect(alarm).toContain('#DC2626')
  })
})

describe('getCornerBracketsHtml', () => {
  it('returns HTML containing four corner bracket spans', () => {
    const html = getCornerBracketsHtml(44)
    expect(html).toContain('corner-brackets')
    expect(html).toContain('top-left')
    expect(html).toContain('top-right')
    expect(html).toContain('bottom-left')
    expect(html).toContain('bottom-right')
  })

  it('computes bracket size as 20% of icon size', () => {
    const html = getCornerBracketsHtml(44)
    expect(html).toContain('8.8px')
  })

  it('scales bracket size proportionally', () => {
    const html = getCornerBracketsHtml(20)
    expect(html).toContain('4px')
  })
})

describe('getDragIndicatorHtml', () => {
  it('returns HTML with drag-indicator class', () => {
    const html = getDragIndicatorHtml()
    expect(html).toContain('drag-indicator')
  })

  it('returns a non-empty string', () => {
    expect(getDragIndicatorHtml().trim().length).toBeGreaterThan(0)
  })
})

// ---------------------------------------------------------------------------
// Dot mode
// ---------------------------------------------------------------------------

describe('dot mode', () => {
  const dotState = () =>
    getNodeMarkerState('normal', false, false, false, false, false, true)

  it('shrinks markers to the dot size', () => {
    expect(dotState().size).toBe(ICON_SIZE.DOT_NORMAL)
  })

  it('keeps dots fully opaque, unlike overlay mode', () => {
    expect(dotState().opacity).toBe(1)
    const overlay = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      true
    )
    expect(overlay.opacity).toBeLessThan(1)
    expect(overlay.size).toBe(ICON_SIZE.OVERLAY_NORMAL)
  })

  it('grows the selected dot enough to find it again', () => {
    const selected = getNodeMarkerState(
      'normal',
      true,
      false,
      false,
      false,
      false,
      true
    )
    expect(selected.size).toBe(ICON_SIZE.DOT_SELECTED)
    expect(selected.size).toBeGreaterThan(ICON_SIZE.DOT_NORMAL)
  })

  it('tags the marker with a dot-mode class', () => {
    expect(dotState().cssClasses).toContain('dot-mode')
  })

  it('yields to overlay mode when both are on', () => {
    const both = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      true,
      true
    )
    expect(both.size).toBe(ICON_SIZE.OVERLAY_NORMAL)
    expect(both.cssClasses).not.toContain('dot-mode')
  })

  // Shape-coding is unreadable at 16 px, so dot mode drops the kind's shape
  // and lets colour carry the status alone. Every marker collapses to the same
  // circle -- which is the point: a smudged rounded square and a smudged
  // diamond are the same smudge, and pretending otherwise claims a fact the
  // pixels cannot carry.
  const GLYPH_PATHS = '<path d="M0 0h1v1H0z" />'
  const SQUARE_MARKER = {
    shape: 'rounded-square',
    glyphPaths: GLYPH_PATHS,
  } as const
  const DIAMOND_MARKER = { shape: 'diamond', glyphPaths: GLYPH_PATHS } as const

  it('collapses a rounded-square marker to a circle in dot mode', () => {
    const full = renderNodeSvg(44, 'normal', false, {
      marker: SQUARE_MARKER,
    })
    expect(full).toContain('<rect')

    const dot = renderNodeSvg(ICON_SIZE.DOT_NORMAL, 'normal', false, {
      marker: SQUARE_MARKER,
      isDotMode: true,
    })
    expect(dot).toContain('<circle')
    expect(dot).not.toContain('<rect')
  })

  it('collapses a diamond marker to a circle in dot mode', () => {
    const full = renderNodeSvg(44, 'normal', false, {
      marker: DIAMOND_MARKER,
    })
    expect(full).toContain('<polygon')

    const dot = renderNodeSvg(ICON_SIZE.DOT_NORMAL, 'normal', false, {
      marker: DIAMOND_MARKER,
      isDotMode: true,
    })
    expect(dot).toContain('<circle')
    expect(dot).not.toContain('<polygon')
  })

  it('keeps the exact status colour on the dot', () => {
    const dot = renderNodeSvg(ICON_SIZE.DOT_NORMAL, 'alarm', false, {
      marker: SQUARE_MARKER,
      isDotMode: true,
    })
    expect(dot).toContain(STATUS_COLORS.alarm.bg)
  })
})

describe('isDotModeActive', () => {
  it('draws dots when dot mode is on and nothing is being dragged', () => {
    expect(isDotModeActive(true, false)).toBe(true)
  })

  it('stands down while the overlay image is being positioned', () => {
    expect(isDotModeActive(true, true)).toBe(false)
  })

  it('stays off when dot mode was never asked for', () => {
    expect(isDotModeActive(false, false)).toBe(false)
    expect(isDotModeActive(false, true)).toBe(false)
  })
})

describe('renderGatewaySvg', () => {
  it('renders at the requested size', () => {
    const svg = renderGatewaySvg(GATEWAY_ICON_SIZE.DOT)
    expect(svg).toContain(`width="${GATEWAY_ICON_SIZE.DOT}"`)
    expect(svg).toContain(`height="${GATEWAY_ICON_SIZE.DOT}"`)
  })

  it('shrinks the gateway well below its normal size in dot mode', () => {
    expect(GATEWAY_ICON_SIZE.DOT).toBeLessThan(GATEWAY_ICON_SIZE.NORMAL / 2)
  })

  it('keeps the hexagon geometry, which is viewBox-relative', () => {
    const small = renderGatewaySvg(GATEWAY_ICON_SIZE.DOT)
    expect(small).toContain('viewBox="0 0 100 100"')
    expect(small).toContain('M 50 17 L 78 33.5')
  })
})

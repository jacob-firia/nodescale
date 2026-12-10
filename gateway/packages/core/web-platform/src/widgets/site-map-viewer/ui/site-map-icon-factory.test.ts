// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { vi, describe, it, expect } from 'vitest'

vi.mock('leaflet', () => ({
  default: {
    divIcon: (options: Record<string, unknown>) => ({ options }),
  },
}))

import { createNodeIcon } from './site-map-viewer-site-map-icon-factory'
import { getNodeMarkerState } from '../model/node-icons.rules'
import type {
  NodeMarkerState,
  NodeIconData,
} from '../../../entities/node/model/node-icons.types'

describe('createNodeIcon', () => {
  const defaultState: NodeMarkerState = {
    size: 44,
    cssClasses: 'node-icon normal',
    isSelected: false,
    isEditing: false,
    isDeemphasized: false,
    opacity: 1,
    zIndexOffset: 0,
  }

  // A fixture glyph, not a real device kind's — the factory composes whatever
  // geometry the resolved kind contributed, and asserting a specific kind's
  // paths here would put pack data back in a generic widget's test.
  const GLYPH = '<path d="M1 2l3 4" />'

  const circleData: NodeIconData = {
    marker: { shape: 'circle', glyphPaths: GLYPH },
  }

  const squareData: NodeIconData = {
    marker: { shape: 'rounded-square', glyphPaths: GLYPH },
  }

  it('creates a DivIcon with SVG content', () => {
    const icon = createNodeIcon('normal', defaultState, circleData)
    const html = icon.options.html as string
    expect(html).toContain('<svg')
  })

  it('renders circle shape for the circle marker', () => {
    const icon = createNodeIcon('normal', defaultState, circleData)
    const html = icon.options.html as string
    expect(html).toContain('<circle')
    expect(html).not.toMatch(/rx="8"/)
  })

  it('renders rounded rectangle shape for the rounded-square marker', () => {
    const icon = createNodeIcon('normal', defaultState, squareData)
    const html = icon.options.html as string
    expect(html).toMatch(/rx=/)
    expect(html).toContain('<rect')
  })

  it('uses correct color for alarm status', () => {
    const icon = createNodeIcon('alarm', defaultState, circleData)
    const html = icon.options.html as string
    expect(html).toContain('#DC2626')
  })

  it('uses correct color for normal status', () => {
    const icon = createNodeIcon('normal', defaultState, circleData)
    const html = icon.options.html as string
    expect(html).toContain('#15803D')
  })

  it('paints the colorOverride fill instead of the status color when provided', () => {
    const icon = createNodeIcon(
      'normal',
      defaultState,
      circleData,
      '#B91C1C'
    )
    const html = icon.options.html as string
    // Override is used …
    expect(html).toContain('#B91C1C')
    // … and the would-be status color (normal green) is NOT.
    expect(html).not.toContain('#15803D')
  })

  it('falls back to the status color when colorOverride is omitted', () => {
    const icon = createNodeIcon('normal', defaultState, circleData)
    const html = icon.options.html as string
    expect(html).toContain('#15803D')
  })

  it('uses distinct colors for rtn and acknowledged', () => {
    const rtnIcon = createNodeIcon('rtn', defaultState, circleData)
    const ackIcon = createNodeIcon('acknowledged', defaultState, circleData)
    const rtnHtml = rtnIcon.options.html as string
    const ackHtml = ackIcon.options.html as string
    expect(rtnHtml).toContain('#CA8A04')
    expect(ackHtml).toContain('#EA580C')
    const rtnMatch = rtnHtml.match(/fill="(#[0-9A-Fa-f]{6})"/)
    const ackMatch = ackHtml.match(/fill="(#[0-9A-Fa-f]{6})"/)
    expect(rtnMatch?.[1]).not.toBe(ackMatch?.[1])
  })

  it('suppresses device glyph at overlay sizes (< 24px)', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      true
    )
    const icon = createNodeIcon('normal', state, circleData)
    const html = typeof icon.options.html === 'string' ? icon.options.html : ''
    expect(html).not.toContain(GLYPH)
  })

  it('renders device glyph at normal sizes (>= 24px)', () => {
    const state = getNodeMarkerState(
      'normal',
      false,
      false,
      false,
      false,
      false
    )
    const icon = createNodeIcon('normal', state, circleData)
    const html = typeof icon.options.html === 'string' ? icon.options.html : ''
    expect(html).toContain(GLYPH)
  })

  it('renders device name label when showLabel is true', () => {
    const icon = createNodeIcon(
      'normal',
      getNodeMarkerState('normal', false, false, false, false, false),
      {
        ...circleData,
        name: 'Node-42',
        showLabel: true,
      }
    )
    const html = typeof icon.options.html === 'string' ? icon.options.html : ''
    expect(html).toContain('Node-42')
  })

  it('does not render label when showLabel is false', () => {
    const icon = createNodeIcon(
      'normal',
      getNodeMarkerState('normal', false, false, false, false, false),
      {
        ...circleData,
        name: 'Node-42',
        showLabel: false,
      }
    )
    const html = typeof icon.options.html === 'string' ? icon.options.html : ''
    expect(html).not.toContain('Node-42')
  })
})

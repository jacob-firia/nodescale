// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * The site map's status-label option, which a product turns on to give a
 * status its own word. Off, the legend and the markers say what they always
 * have; on, a node whose setup is not finished reads "Setup" in the legend,
 * on hover and in its accessible name.
 */

import { describe, it, expect } from 'vitest'
import {
  toFleetStatusLegendRows,
  toMarkerAccessibleName,
  toMarkerStatusLabel,
  type MappableNode,
} from './site-map.presenters'

const SETUP = { pending: 'Setup' } as const

function node(overrides: Partial<MappableNode> = {}): MappableNode {
  return {
    lat: 1,
    lng: 1,
    online: true,
    nodeStatus: 'normal',
    inService: true,
    ...overrides,
  }
}

describe('status labels off (the default)', () => {
  it('keeps every legend word', () => {
    expect(toFleetStatusLegendRows([]).map(r => r.label)).toEqual([
      'Alarm',
      'Cleared, unacked',
      'Acknowledged',
      'Normal',
      'Commissioning',
      'Offline',
      'Out of service',
    ])
  })

  it('names a pending marker as commissioning', () => {
    expect(toMarkerStatusLabel('pending')).toBe('Commissioning')
    expect(toMarkerAccessibleName('Maintenance Bay', 'pending')).toBe(
      'Maintenance Bay, commissioning'
    )
  })
})

describe('status labels on', () => {
  it('calls the pending row Setup and leaves every other word', () => {
    const labels = toFleetStatusLegendRows([], SETUP).map(r => r.label)
    expect(labels).toEqual([
      'Alarm',
      'Cleared, unacked',
      'Acknowledged',
      'Normal',
      'Setup',
      'Offline',
      'Out of service',
    ])
  })

  it('says the same word on hover and to a screen reader', () => {
    expect(toMarkerStatusLabel('pending', SETUP)).toBe('Setup')
    expect(toMarkerAccessibleName('Maintenance Bay', 'pending', SETUP)).toBe(
      'Maintenance Bay, setup'
    )
    expect(toMarkerAccessibleName('Cold Store', 'alarm', SETUP)).toBe(
      'Cold Store, in alarm'
    )
  })

  it('counts an unfinished, in-service node as Setup', () => {
    const rows = toFleetStatusLegendRows(
      [
        node({ nodeStatus: 'pending', inService: true }),
        node({ nodeStatus: 'pending' }),
        node(),
      ],
      SETUP
    )
    const byStatus = Object.fromEntries(rows.map(r => [r.status, r.count]))
    expect(byStatus).toMatchObject({ pending: 2, normal: 1, outOfService: 0 })
  })

  it('counts an unfinished node taken out of service as out of service', () => {
    const rows = toFleetStatusLegendRows(
      [node({ nodeStatus: 'pending', inService: false })],
      SETUP
    )
    const byStatus = Object.fromEntries(rows.map(r => [r.status, r.count]))
    expect(byStatus).toMatchObject({ pending: 0, outOfService: 1 })
  })
})

// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, test, expect, beforeEach } from 'vitest'

import {
  registerDashboardTile,
  getDashboardTiles,
  clearDashboardTiles,
} from './dashboard-tile-slots'
import type { DashboardTile } from '../../device-registry/contract'

const Noop = () => null

function tile(over: Partial<DashboardTile> = {}): DashboardTile {
  return { id: 'a', component: Noop, region: 'kpi', ...over }
}

beforeEach(clearDashboardTiles)

describe('dashboard tile slots', () => {
  test('an unregistered region is empty', () => {
    expect(getDashboardTiles('kpi')).toEqual([])
  })

  test('returns tiles registered for the requested region', () => {
    registerDashboardTile(tile())
    expect(getDashboardTiles('kpi').map(t => t.id)).toEqual(['a'])
  })

  test('does not leak a tile across regions', () => {
    registerDashboardTile(tile({ region: 'detail' }))
    expect(getDashboardTiles('kpi')).toEqual([])
  })

  test('registering the same id twice replaces rather than duplicates', () => {
    registerDashboardTile(tile({ order: 1 }))
    registerDashboardTile(tile({ order: 2 }))

    const found = getDashboardTiles('kpi')
    expect(found).toHaveLength(1)
    expect(found[0]?.order).toBe(2)
  })

  test('sorts by order, and keeps registration order within a tie', () => {
    registerDashboardTile(tile({ id: 'late', order: 10 }))
    registerDashboardTile(tile({ id: 'tie-first' }))
    registerDashboardTile(tile({ id: 'tie-second' }))
    registerDashboardTile(tile({ id: 'early', order: -1 }))

    expect(getDashboardTiles('kpi').map(t => t.id)).toEqual([
      'early',
      'tie-first',
      'tie-second',
      'late',
    ])
  })
})

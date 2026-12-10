// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'

import {
  toBatteryColorViewModel,
  toSignalColorViewModel,
  toFilteredNodesViewModels,
  toRepositioningBarViewModel,
  toFleetFrameViewModel,
  toFleetStatusLegendRows,
  toMarkerStatusLabel,
  toMarkerAccessibleName,
  FLEET_BOUNDS_MIN_SPAN_DEG,
} from './site-map.presenters'
import type { MappableNode } from './site-map.presenters'
import { STATUS_COLORS } from './site-map.constants'
import {
  buildMapFilters,
  buildFilterableNode,
  buildRepositioningInput,
  buildNodeNameEntry,
} from './site-map.builders'

// ============================================================================
// toFilteredNodesViewModels
// ============================================================================

describe('toFilteredNodesViewModels', () => {
  const nodes = [
    buildFilterableNode({ online: true, nodeStatus: 'normal' }),
    buildFilterableNode({ online: false, nodeStatus: 'normal' }),
    buildFilterableNode({ online: true, nodeStatus: 'alarm' }),
    buildFilterableNode({ online: true, nodeStatus: 'rtn' }),
  ]

  it('an alarm-state filter leaves out a device out of service', () => {
    const parked = buildFilterableNode({
      online: true,
      nodeStatus: 'alarm',
      inService: false,
    })
    const filters = buildMapFilters({ status: 'alarm' })
    expect(toFilteredNodesViewModels([parked], filters)).toHaveLength(0)
    expect(
      toFilteredNodesViewModels([parked], buildMapFilters())
    ).toHaveLength(1)
  })

  it('returns all nodes when filters are "all"', () => {
    const filters = buildMapFilters()
    expect(toFilteredNodesViewModels(nodes, filters)).toHaveLength(4)
  })

  it('filters to online only', () => {
    const filters = buildMapFilters({ connectivity: 'online' })
    const result = toFilteredNodesViewModels(nodes, filters)
    expect(result).toHaveLength(3)
    expect(result.every(wp => wp.online)).toBe(true)
  })

  it('filters to offline only', () => {
    const filters = buildMapFilters({ connectivity: 'offline' })
    const result = toFilteredNodesViewModels(nodes, filters)
    expect(result).toHaveLength(1)
    expect(result.every(wp => !wp.online)).toBe(true)
  })

  it('filters by alarm status', () => {
    const filters = buildMapFilters({ status: 'alarm' })
    const result = toFilteredNodesViewModels(nodes, filters)
    expect(result).toHaveLength(1)
    expect(result[0]?.nodeStatus).toBe('alarm')
  })

  it('filters by rtn status', () => {
    const filters = buildMapFilters({ status: 'rtn' })
    const result = toFilteredNodesViewModels(nodes, filters)
    expect(result).toHaveLength(1)
    expect(result[0]?.nodeStatus).toBe('rtn')
  })

  it('combines connectivity and status filters', () => {
    const filters = buildMapFilters({ connectivity: 'online', status: 'alarm' })
    const result = toFilteredNodesViewModels(nodes, filters)
    expect(result).toHaveLength(1)
    expect(result[0]?.online).toBe(true)
    expect(result[0]?.nodeStatus).toBe('alarm')
  })

  it('returns empty array when no nodes match', () => {
    const filters = buildMapFilters({
      connectivity: 'offline',
      status: 'alarm',
    })
    const result = toFilteredNodesViewModels(nodes, filters)
    expect(result).toHaveLength(0)
  })

  it('returns empty array for empty input', () => {
    const filters = buildMapFilters()
    expect(toFilteredNodesViewModels([], filters)).toHaveLength(0)
  })
})

// ============================================================================
// toRepositioningBarViewModel
// ============================================================================

describe('toRepositioningBarViewModel', () => {
  it('returns inactive state when repositioning is inactive', () => {
    const input = buildRepositioningInput()
    const result = toRepositioningBarViewModel(input, [])
    expect(result.isActive).toBe(false)
    expect(result.nodeName).toBe('Device')
    expect(result.positionLabel).toBeNull()
  })

  it('returns node name from list when found', () => {
    const input = buildRepositioningInput({
      isActive: true,
      nodeId: 'wp-1',
      currentDragPosition: { lat: 12.345, lng: -45.678 },
    })
    const nodes = [buildNodeNameEntry({ id: 'wp-1', name: 'Sensor A' })]
    const result = toRepositioningBarViewModel(input, nodes)
    expect(result.isActive).toBe(true)
    expect(result.nodeName).toBe('Sensor A')
  })

  it('falls back to nodeId when name is null', () => {
    const input = buildRepositioningInput({
      isActive: true,
      nodeId: 'wp-2',
      currentDragPosition: { lat: 12.345, lng: -45.678 },
    })
    const nodes = [buildNodeNameEntry({ id: 'wp-2', name: null })]
    const result = toRepositioningBarViewModel(input, nodes)
    expect(result.nodeName).toBe('wp-2')
  })

  it('falls back to nodeId when node not in list', () => {
    const input = buildRepositioningInput({
      isActive: true,
      nodeId: 'wp-99',
      currentDragPosition: { lat: 12.345, lng: -45.678 },
    })
    const result = toRepositioningBarViewModel(input, [])
    expect(result.nodeName).toBe('wp-99')
  })

  it('falls back to "Device" when nodeId is null', () => {
    const input = buildRepositioningInput({
      isActive: true,
      nodeId: null,
      currentDragPosition: null,
    })
    const result = toRepositioningBarViewModel(input, [])
    expect(result.nodeName).toBe('Device')
  })

  it('formats position label with 6 decimal places', () => {
    const input = buildRepositioningInput({
      isActive: true,
      nodeId: 'wp-1',
      currentDragPosition: { lat: 12.345678, lng: -45.678901 },
    })
    const result = toRepositioningBarViewModel(input, [])
    expect(result.positionLabel).toBe('12.345678, -45.678901')
  })

  it('returns null position label when no drag position', () => {
    const input = buildRepositioningInput({
      isActive: true,
      nodeId: 'wp-1',
      currentDragPosition: null,
    })
    const result = toRepositioningBarViewModel(input, [])
    expect(result.positionLabel).toBeNull()
  })
})

// ============================================================================
// toBatteryColorViewModel
// ============================================================================

describe('toBatteryColorViewModel', () => {
  it('returns green at 40%', () => {
    expect(toBatteryColorViewModel(40)).toBe('green')
  })

  it('returns green above 40%', () => {
    expect(toBatteryColorViewModel(100)).toBe('green')
  })

  it('returns yellow at 20%', () => {
    expect(toBatteryColorViewModel(20)).toBe('yellow')
  })

  it('returns yellow between 20 and 39%', () => {
    expect(toBatteryColorViewModel(39)).toBe('yellow')
  })

  it('returns red below 20%', () => {
    expect(toBatteryColorViewModel(19)).toBe('red')
  })

  it('returns red at 0%', () => {
    expect(toBatteryColorViewModel(0)).toBe('red')
  })
})

// ============================================================================
// toSignalColorViewModel
// ============================================================================

describe('toSignalColorViewModel', () => {
  it('returns gray when signal is null', () => {
    expect(toSignalColorViewModel(null)).toBe('gray')
  })

  // Mesh % is poll success, graded with the Mesh badge's cut-offs.
  it.each([
    [100, 'green'],
    [91, 'green'],
    [90, 'yellow'],
    [61, 'yellow'],
    [60, 'red'],
    [0, 'red'],
  ])('%i percent is %s', (pct, color) => {
    expect(toSignalColorViewModel(pct)).toBe(color)
  })
})

// ============================================================================
// toFleetFrameViewModel
// ============================================================================

function mappable(
  lat: number | null,
  lng: number | null,
  overrides: Partial<MappableNode> = {}
): MappableNode {
  return {
    lat,
    lng,
    online: true,
    nodeStatus: 'normal',
    inService: true,
    ...overrides,
  }
}

describe('toFleetFrameViewModel', () => {
  it('spans every placed device, with no slack around a real field', () => {
    const frame = toFleetFrameViewModel([
      mappable(34.7, -86.6),
      mappable(34.9, -86.4),
      mappable(34.8, -86.5),
    ])
    expect(frame.bounds).toEqual([
      [34.7, -86.6],
      [34.9, -86.4],
    ])
    expect(frame.positionedCount).toBe(3)
  })

  it('widens only the axis that falls under the floor', () => {
    // A single row: wide in longitude, zero span in latitude.
    const frame = toFleetFrameViewModel([
      mappable(34.8, -86.6),
      mappable(34.8, -86.5),
    ])
    const [[south, west], [north, east]] = frame.bounds!
    expect(east - west).toBeCloseTo(0.1, 10)
    expect(north - south).toBeCloseTo(FLEET_BOUNDS_MIN_SPAN_DEG, 10)
  })

  it('returns no bounds when nothing is placed', () => {
    const frame = toFleetFrameViewModel([mappable(null, null)])
    expect(frame.bounds).toBeNull()
    expect(frame.positionedCount).toBe(0)
  })

  it('counts the unplaced devices instead of hiding them', () => {
    const frame = toFleetFrameViewModel([
      mappable(34.7, -86.6),
      mappable(null, null),
      mappable(null, -86.5),
      mappable(34.8, null),
    ])
    expect(frame.positionedCount).toBe(1)
    expect(frame.withoutPositionCount).toBe(3)
    expect(frame.withoutPositionLabel).toBe('3 devices without position')
  })

  it('says nothing when every device is placed', () => {
    const frame = toFleetFrameViewModel([mappable(34.7, -86.6)])
    expect(frame.withoutPositionLabel).toBeNull()
  })

  it('speaks singular for one unplaced device', () => {
    const frame = toFleetFrameViewModel([mappable(null, null)])
    expect(frame.withoutPositionLabel).toBe('1 device without position')
  })

  it('keeps (0, 0) — a real coordinate — inside the frame', () => {
    const frame = toFleetFrameViewModel([mappable(0, 0)])
    expect(frame.positionedCount).toBe(1)
    expect(frame.withoutPositionCount).toBe(0)
  })

  it('pads a single device so the fit does not slam to max zoom', () => {
    const frame = toFleetFrameViewModel([mappable(34.7, -86.6)])
    expect(frame.bounds).not.toBeNull()
    const [[south, west], [north, east]] = frame.bounds!
    expect(north - south).toBeCloseTo(FLEET_BOUNDS_MIN_SPAN_DEG, 10)
    expect(east - west).toBeCloseTo(FLEET_BOUNDS_MIN_SPAN_DEG, 10)
    // Still centred on the device it framed.
    expect((north + south) / 2).toBeCloseTo(34.7, 10)
    expect((east + west) / 2).toBeCloseTo(-86.6, 10)
  })

  it('handles an empty fleet', () => {
    const frame = toFleetFrameViewModel([])
    expect(frame.bounds).toBeNull()
    expect(frame.withoutPositionCount).toBe(0)
    expect(frame.withoutPositionLabel).toBeNull()
  })
})

// ============================================================================
// toFleetStatusLegendRows
// ============================================================================

describe('toFleetStatusLegendRows', () => {
  it('lists every status, worst first, even at zero', () => {
    const rows = toFleetStatusLegendRows([])
    expect(rows.map(r => r.status)).toEqual([
      'alarm',
      'rtn',
      'acknowledged',
      'normal',
      'pending',
      'offline',
      'outOfService',
    ])
    expect(rows.every(r => r.count === 0)).toBe(true)
  })

  it('draws the Out of service row even when no device is out of service', () => {
    const row = toFleetStatusLegendRows([mappable(1, 1)]).find(
      r => r.status === 'outOfService'
    )
    expect(row).toMatchObject({ label: 'Out of service', count: 0 })
  })

  it('counts an out-of-service row as that, not by its alarms', () => {
    // Otherwise the legend would read "Alarm 3" for three out-of-service
    // devices whose alarms no alarm list shows.
    const rows = toFleetStatusLegendRows([
      mappable(1, 1, { nodeStatus: 'alarm', inService: false }),
      mappable(1, 1, {
        online: false,
        nodeStatus: 'alarm',
        inService: false,
      }),
      mappable(1, 1, { nodeStatus: 'alarm' }),
    ])
    const byStatus = Object.fromEntries(rows.map(r => [r.status, r.count]))
    expect(byStatus.outOfService).toBe(2)
    expect(byStatus.alarm).toBe(1)
    expect(byStatus.offline).toBe(0)
  })

  it('counts by the status the marker is actually drawn from', () => {
    // An alarming device that is offline draws grey, so it must count as
    // offline here too — otherwise the key contradicts the map.
    const rows = toFleetStatusLegendRows([
      mappable(1, 1, { online: false, nodeStatus: 'alarm' }),
    ])
    const byStatus = Object.fromEntries(rows.map(r => [r.status, r.count]))
    expect(byStatus.offline).toBe(1)
    expect(byStatus.alarm).toBe(0)
  })

  it('folds online into normal, which share a colour', () => {
    const rows = toFleetStatusLegendRows([
      mappable(1, 1, { nodeStatus: 'normal' }),
      mappable(1, 1, { nodeStatus: 'online' }),
    ])
    const normal = rows.find(r => r.status === 'normal')
    expect(normal?.count).toBe(2)
    expect(rows.filter(r => r.status === 'online')).toHaveLength(0)
  })

  it('accounts for every device exactly once', () => {
    const fleet = [
      mappable(1, 1, { nodeStatus: 'alarm' }),
      mappable(1, 1, { nodeStatus: 'rtn' }),
      mappable(1, 1, { nodeStatus: 'acknowledged' }),
      mappable(1, 1, { nodeStatus: 'normal' }),
      mappable(1, 1, { nodeStatus: 'online' }),
      mappable(1, 1, { nodeStatus: 'pending' }),
      mappable(1, 1, { online: false, nodeStatus: 'normal' }),
    ]
    const total = toFleetStatusLegendRows(fleet).reduce(
      (sum, r) => sum + r.count,
      0
    )
    expect(total).toBe(fleet.length)
  })

  it('carries the same hex the marker paints', () => {
    const rows = toFleetStatusLegendRows([])
    const alarm = rows.find(r => r.status === 'alarm')
    expect(alarm?.color).toBe(STATUS_COLORS.alarm.bg)
  })

  it('labels rows the same way the hover tooltip does', () => {
    const rows = toFleetStatusLegendRows([])
    for (const row of rows) {
      expect(row.label).toBe(toMarkerStatusLabel(row.status))
    }
  })
})

describe('toMarkerStatusLabel', () => {
  it('gives online and normal the same word, as they share a colour', () => {
    expect(toMarkerStatusLabel('online')).toBe(toMarkerStatusLabel('normal'))
  })

  it('distinguishes cleared-unacked from acknowledged', () => {
    expect(toMarkerStatusLabel('rtn')).not.toBe(
      toMarkerStatusLabel('acknowledged')
    )
  })
})

describe('toMarkerAccessibleName', () => {
  it('names the device and its state, as a screen reader says it', () => {
    expect(toMarkerAccessibleName('Cold Storage A', 'alarm')).toBe(
      'Cold Storage A, in alarm'
    )
    expect(toMarkerAccessibleName('Maintenance Bay', 'online')).toBe(
      'Maintenance Bay, normal'
    )
    expect(toMarkerAccessibleName('N-3', 'rtn')).toBe(
      'N-3, alarm cleared, unacked'
    )
  })

  it('says a device taken out of service is out of service, not its alarm', () => {
    expect(toMarkerAccessibleName('N-4', 'outOfService')).toBe(
      'N-4, out of service'
    )
  })
})

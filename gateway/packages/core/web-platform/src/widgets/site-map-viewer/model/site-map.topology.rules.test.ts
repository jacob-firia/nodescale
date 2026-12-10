// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

import { describe, it, expect } from 'vitest'

import { zTopologyResponse } from '../../../shared/api/generated/zod.gen'
import {
  MESH_QUALITY_COLORS,
  buildMeshLines,
  describeMeshCoverage,
  meshDepths,
} from './site-map.topology.rules'
import type {
  MeshLinkDetails,
  TopologyResponse,
} from './site-map.topology.types'

// ---------------------------------------------------------------------------
// Builders — raw JSON as the endpoint serves it, parsed through the generated
// schema so timestamps arrive as the app sees them.
// ---------------------------------------------------------------------------

const AS_OF = '2026-09-22T12:00:00Z'

type RawEdge = Record<string, unknown>

function edge(overrides: RawEdge): RawEdge {
  return {
    src: 'a',
    dst: 'br',
    kind: 'parent',
    uplink: true,
    source: 'border_router',
    observedAt: AS_OF,
    ageS: 0,
    stale: false,
    lqOut: null,
    lqIn: null,
    linkMarginDb: null,
    rssiDbm: null,
    rssiOutDbm: null,
    rssiInDbm: null,
    pathCost: null,
    quality: 'unknown',
    qualityBasis: 'none',
    ...overrides,
  }
}

function node(key: string, lat: number | null, extra: RawEdge = {}): RawEdge {
  return {
    key,
    role: 'router',
    nodeId: key,
    mac: `mac-${key}`,
    lat,
    lng: lat === null ? null : -86,
    ...extra,
  }
}

function response(
  edges: RawEdge[],
  technology: 'wisun' | 'thread' = 'thread',
  nodes: RawEdge[] = [
    node('br', 36, { role: 'border_router', nodeId: null, mac: null }),
    node('a', 36.1),
    node('b', 36.2),
  ]
): TopologyResponse {
  return zTopologyResponse.parse({
    links: [],
    gatewayLat: 36,
    gatewayLng: -86,
    technology,
    asOf: AS_OF,
    complete: true,
    unreachable: [],
    nodes,
    edges,
  })
}

const ALL = new Set(['a', 'b'])
const UPLINKS_ONLY = { visibleNodeIds: ALL, showAllLinks: false }

// ---------------------------------------------------------------------------
// buildMeshLines
// ---------------------------------------------------------------------------

describe('buildMeshLines', () => {
  it('draws an uplink between the two placed nodes', () => {
    const lines = buildMeshLines(response([edge({})]), UPLINKS_ONLY)
    expect(lines).toHaveLength(1)
    expect(lines[0]!.positions).toEqual([
      [36.1, -86],
      [36, -86],
    ])
  })

  it('colours by the band the server assigned', () => {
    const lines = buildMeshLines(
      response([
        edge({ src: 'a', quality: 'good', qualityBasis: 'margin' }),
        edge({ src: 'b', dst: 'a', quality: 'weak', qualityBasis: 'lq' }),
      ]),
      UPLINKS_ONLY
    )
    expect(lines.map(l => l.color)).toEqual([
      MESH_QUALITY_COLORS.good,
      MESH_QUALITY_COLORS.weak,
    ])
  })

  it('keeps the established palette', () => {
    expect(MESH_QUALITY_COLORS).toEqual({
      good: '#15803D',
      fair: '#CA8A04',
      weak: '#DC2626',
      unknown: '#6B7280',
    })
  })

  it('weights a good uplink heaviest and an unmeasured one lightest', () => {
    const lines = buildMeshLines(
      response([
        edge({ src: 'a', quality: 'good' }),
        edge({ src: 'b', dst: 'a', quality: 'unknown' }),
      ]),
      UPLINKS_ONLY
    )
    expect(lines.map(l => l.weight)).toEqual([3, 1])
  })

  it('dashes a stale edge and leaves a fresh one solid', () => {
    const lines = buildMeshLines(
      response([
        edge({ src: 'a', stale: true, ageS: 1200 }),
        edge({ src: 'b', dst: 'a' }),
      ]),
      UPLINKS_ONLY
    )
    expect(lines[0]!.dashArray).toBeDefined()
    expect(lines[0]!.stale).toBe(true)
    expect(lines[1]!.dashArray).toBeUndefined()
  })

  it('hides spare links unless all links are asked for', () => {
    const data = response([
      edge({ src: 'a' }),
      edge({ src: 'a', dst: 'b', kind: 'neighbor', uplink: false }),
    ])
    expect(buildMeshLines(data, UPLINKS_ONLY)).toHaveLength(1)
    const all = buildMeshLines(data, { ...UPLINKS_ONLY, showAllLinks: true })
    expect(all).toHaveLength(2)
    const spare = all.find(l => !l.uplink)!
    expect(spare.weight).toBe(1)
    expect(spare.opacity).toBeLessThan(all.find(l => l.uplink)!.opacity)
  })

  it('draws uplinks above spare links', () => {
    const lines = buildMeshLines(
      response([
        edge({ src: 'a', dst: 'b', kind: 'neighbor', uplink: false }),
        edge({ src: 'a' }),
      ]),
      { ...UPLINKS_ONLY, showAllLinks: true }
    )
    expect(lines.map(l => l.uplink)).toEqual([false, true])
  })

  it('skips an edge whose end has no position', () => {
    const data = response([edge({ src: 'a' })], 'thread', [
      node('br', 36, { role: 'border_router', nodeId: null }),
      node('a', null),
    ])
    expect(buildMeshLines(data, UPLINKS_ONLY)).toEqual([])
  })

  it('skips an edge to a node the graph does not list', () => {
    const data = response([edge({ src: 'ghost' })])
    expect(buildMeshLines(data, UPLINKS_ONLY)).toEqual([])
  })

  it('drops the uplink of a node filtered off the map', () => {
    const data = response([edge({ src: 'a' }), edge({ src: 'b', dst: 'a' })])
    const lines = buildMeshLines(data, {
      visibleNodeIds: new Set(['b']),
      showAllLinks: false,
    })
    // b's uplink still reaches its (hidden) parent.
    expect(lines.map(l => l.key)).toEqual(['b>a:parent'])
  })

  it('drops a spare link unless both ends are on the map', () => {
    const data = response([
      edge({ src: 'a', dst: 'b', kind: 'neighbor', uplink: false }),
    ])
    const lines = buildMeshLines(data, {
      visibleNodeIds: new Set(['a']),
      showAllLinks: true,
    })
    expect(lines).toEqual([])
  })

  it('gives each line a unique key', () => {
    const data = response([
      edge({ src: 'a', kind: 'route' }),
      edge({ src: 'a', dst: 'b', kind: 'route', uplink: false }),
      edge({ src: 'a', dst: 'b', kind: 'neighbor', uplink: false }),
    ])
    const keys = buildMeshLines(data, {
      ...UPLINKS_ONLY,
      showAllLinks: true,
    }).map(l => l.key)
    expect(new Set(keys).size).toBe(keys.length)
  })
})

// ---------------------------------------------------------------------------
// The link card (describeMeshLink, reached through the lines it labels)
// ---------------------------------------------------------------------------

const NAMES = new Map([
  ['a', 'N-1'],
  ['b', 'N-3'],
])

function detailsFor(
  overrides: RawEdge,
  technology: 'wisun' | 'thread' = 'thread',
  nodeNames: ReadonlyMap<string, string> | undefined = NAMES
): MeshLinkDetails {
  return buildMeshLines(response([edge(overrides)], technology), {
    ...UPLINKS_ONLY,
    showAllLinks: true,
    nodeNames,
  })[0]!.details
}

describe('mesh link card', () => {
  it('names the mesh, whichever stack drew it', () => {
    expect(detailsFor({}, 'thread').mesh).toBe('Thread')
    expect(detailsFor({}, 'wisun').mesh).toBe('Wi-SUN')
  })

  it('names the ends as the map does, the border router as Gateway', () => {
    const { from, to } = detailsFor({ dst: 'b' })
    expect([from.name, to.name]).toEqual(['N-1', 'N-3'])
    expect(detailsFor({}).to.name).toBe('Gateway')
  })

  it('falls back to the MAC for a node it has no name for', () => {
    expect(detailsFor({}, 'thread', new Map()).from.name).toBe('mac-a')
  })

  it('puts under each end the RSSI that end receives at', () => {
    // rssiIn: src hearing dst. rssiOut: dst hearing src.
    const { from, to, linkRssiDbm } = detailsFor({
      dst: 'b',
      rssiInDbm: -45.4,
      rssiOutDbm: -50,
      rssiDbm: -45,
    })
    expect([from.rssiDbm, to.rssiDbm]).toEqual([-45, -50])
    expect(linkRssiDbm).toBeNull()
  })

  it('leaves an unmeasured direction empty rather than borrowing the other', () => {
    const { from, to } = detailsFor({ rssiOutDbm: -60 })
    expect([from.rssiDbm, to.rssiDbm]).toEqual([null, -60])
  })

  it('shows a reading of the whole link only when neither end has one', () => {
    // A Wi-SUN node's meshRssi averages both directions.
    const wisun = detailsFor({ rssiDbm: -70, quality: 'good' }, 'wisun')
    expect([wisun.from.rssiDbm, wisun.to.rssiDbm]).toEqual([null, null])
    expect(wisun.linkRssiDbm).toBe(-70)
  })

  it('treats the -255 no-reading sentinel as no reading', () => {
    const { from, linkRssiDbm } = detailsFor(
      { rssiDbm: -255, rssiInDbm: -255 },
      'wisun'
    )
    expect(from.rssiDbm).toBeNull()
    expect(linkRssiDbm).toBeNull()
  })

  it('gives the hop depth of the end farther from the gateway', () => {
    const data = response([
      edge({ src: 'a', dst: 'br' }),
      edge({ src: 'b', dst: 'a' }),
    ])
    const lines = buildMeshLines(data, UPLINKS_ONLY)
    const hops = Object.fromEntries(lines.map(l => [l.key, l.details.hops]))
    expect(hops).toEqual({ 'a>br:parent': 1, 'b>a:parent': 2 })
  })

  it('flags a stale link', () => {
    expect(detailsFor({ ageS: 1200, stale: true }).stale).toBe(true)
    expect(detailsFor({}).stale).toBe(false)
  })
})

describe('meshDepths', () => {
  it('counts uplinks to the border router, which is depth 0', () => {
    const depths = meshDepths(
      response([edge({ src: 'b', dst: 'a' }), edge({ src: 'a', dst: 'br' })])
    )
    expect(Object.fromEntries(depths)).toEqual({ br: 0, a: 1, b: 2 })
  })

  it('follows only uplinks, not spare links', () => {
    const depths = meshDepths(
      response([
        edge({ src: 'a', dst: 'br' }),
        edge({ src: 'b', dst: 'br', kind: 'neighbor', uplink: false }),
      ])
    )
    expect(depths.has('b')).toBe(false)
  })

  it('gives no depth to a node whose uplinks loop', () => {
    const depths = meshDepths(
      response([edge({ src: 'a', dst: 'b' }), edge({ src: 'b', dst: 'a' })])
    )
    expect([depths.has('a'), depths.has('b')]).toEqual([false, false])
  })
})

describe('describeMeshCoverage', () => {
  function partial(unreachable: string[], edges: RawEdge[]): TopologyResponse {
    return { ...response(edges), complete: false, unreachable }
  }

  it('says nothing for a graph the border router vouches complete', () => {
    expect(describeMeshCoverage(response([edge({})]))).toBeNull()
  })

  it('counts the routers a sweep could not reach', () => {
    expect(describeMeshCoverage(partial(['r1'], [edge({})]))).toBe(
      'Mesh map incomplete — 1 router did not answer'
    )
    expect(describeMeshCoverage(partial(['r1', 'r2'], []))).toBe(
      'Mesh map incomplete — 2 routers did not answer'
    )
  })

  it('hedges a partial graph that names no missing router', () => {
    expect(describeMeshCoverage(partial([], [edge({})]))).toBe(
      'Mesh map may be incomplete'
    )
  })

  it('leaves an empty graph to speak for itself', () => {
    expect(describeMeshCoverage(partial([], []))).toBeNull()
  })
})

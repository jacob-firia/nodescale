// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One renderer, two mesh stacks.
 *
 * The same `MeshLinesLayer` is fed a Wi-SUN graph (a wsbrd parent tree:
 * IPv6 keys, RSSI from each node's own meshRssi, nothing else) and a Thread
 * graph (a router mesh: RLOC keys, margin / RSSI / link quality in various
 * combinations, a stale edge, spare router links, an unreachable router).
 * Both fixtures are the endpoint's JSON parsed through the generated schema.
 * Each link is drawn twice, the visible line and a transparent wide twin that
 * takes the click; the mock tells them apart by Leaflet's `interactive`.
 *
 * The Leaflet bindings are replaced by plain elements that expose the line
 * styling as data attributes: jsdom cannot lay out a Leaflet map, and what is
 * pinned here is what the renderer asks Leaflet to draw, not Leaflet itself.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'

import { zTopologyResponse } from '../../../shared/api/generated/zod.gen'
import type { TopologyResponse } from '../model/site-map.topology.types'
import {
  MESH_HIT_WEIGHT,
  MESH_QUALITY_COLORS,
} from '../model/site-map.topology.rules'
import { useSiteMapStore } from '../api/site-map.store'

vi.mock('./site-map-viewer-leaflet', () => ({
  Polyline: ({
    children,
    pathOptions,
    positions,
    interactive,
  }: {
    children?: ReactNode
    interactive?: boolean
    pathOptions: {
      color: string
      weight: number
      opacity: number
      dashArray?: string
    }
    positions: [number, number][]
  }) => (
    <div
      // The drawn line takes no events; its transparent twin takes them.
      data-testid={interactive === false ? 'mesh-line' : 'mesh-hit'}
      data-color={pathOptions.color}
      data-weight={pathOptions.weight}
      data-opacity={pathOptions.opacity}
      data-dash={pathOptions.dashArray ?? ''}
      data-positions={JSON.stringify(positions)}
    >
      {children}
    </div>
  ),
  Tooltip: ({ children }: { children: ReactNode }) => (
    <div data-testid="mesh-tooltip">{children}</div>
  ),
  Popup: ({ children }: { children: ReactNode }) => (
    <div data-testid="mesh-popup">{children}</div>
  ),
  useMap: () => ({ getContainer: () => document.body }),
}))

const topology = vi.hoisted(() => ({
  data: undefined as unknown,
  /** Per-mesh graphs, when a test draws two meshes; else `data` for any. */
  byMesh: null as Record<string, unknown> | null,
  requested: [] as (string | null)[],
}))
vi.mock('../api/site-map.topology.queries', () => ({
  useSiteMapTopology: (_enabled: boolean, mesh: string | null) => {
    topology.requested.push(mesh)
    return {
      data: topology.byMesh && mesh ? topology.byMesh[mesh] : topology.data,
    }
  },
}))

/** The gateway's running meshes, by radio; null on a one-mesh gateway. */
const meshes = vi.hoisted(() => ({
  labels: null as ReadonlyMap<string, string> | null,
}))
vi.mock('../../../entities/mesh', async importOriginal => ({
  ...(await importOriginal<typeof import('../../../entities/mesh')>()),
  useMeshLabels: () => meshes.labels,
}))

const { MeshLinesLayer, MeshOverlay } =
  await import('./site-map-viewer-site-map-mesh-overlay')

// ---------------------------------------------------------------------------
// Fixtures
// ---------------------------------------------------------------------------

const AS_OF = '2026-09-22T12:00:00Z'

const BLANK_READINGS = {
  lqOut: null,
  lqIn: null,
  linkMarginDb: null,
  rssiDbm: null,
  rssiOutDbm: null,
  rssiInDbm: null,
  pathCost: null,
}

/** A wsbrd tree: border router, a router, a leaf behind it. */
const WSBRD = zTopologyResponse.parse({
  links: [],
  gatewayLat: 40,
  gatewayLng: -40,
  technology: 'wisun',
  asOf: AS_OF,
  complete: true,
  unreachable: [],
  nodes: [
    {
      key: 'fd00::1',
      role: 'border_router',
      nodeId: null,
      mac: null,
      lat: 40,
      lng: -40,
    },
    {
      key: 'fd00::a',
      role: 'router',
      nodeId: 'wp-a',
      mac: '00:00:5e:ef:10:00:00:0a',
      lat: 40.001,
      lng: -40,
    },
    {
      key: 'fd00::b',
      role: 'leaf',
      nodeId: 'wp-b',
      mac: '00:00:5e:ef:10:00:00:0b',
      lat: 40.002,
      lng: -40,
    },
  ],
  edges: [
    {
      src: 'fd00::a',
      dst: 'fd00::1',
      kind: 'parent',
      uplink: true,
      source: 'border_router',
      observedAt: AS_OF,
      ageS: 0,
      stale: false,
      ...BLANK_READINGS,
      rssiDbm: -60,
      quality: 'good',
      qualityBasis: 'rssi',
    },
    {
      src: 'fd00::b',
      dst: 'fd00::a',
      kind: 'parent',
      uplink: true,
      source: 'border_router',
      observedAt: AS_OF,
      ageS: 0,
      stale: false,
      ...BLANK_READINGS,
      rssiDbm: -88,
      quality: 'weak',
      qualityBasis: 'rssi',
    },
  ],
})

/** A Thread mesh: two routers, a child, one stale uplink, one spare link. */
const THREAD = zTopologyResponse.parse({
  links: [],
  gatewayLat: 40,
  gatewayLng: -40,
  technology: 'thread',
  asOf: AS_OF,
  complete: false,
  unreachable: ['1a2b3c4d5e6f7081'],
  nodes: [
    {
      key: 'mock-border-router',
      role: 'border_router',
      nodeId: null,
      mac: null,
      lat: 40,
      lng: -40,
    },
    {
      key: '0400',
      role: 'router',
      nodeId: 'wp-r1',
      mac: 'r1',
      lat: 40.001,
      lng: -40.001,
    },
    {
      key: '0800',
      role: 'router',
      nodeId: 'wp-r2',
      mac: 'r2',
      lat: 40.002,
      lng: -40.002,
    },
    {
      key: '0801',
      role: 'leaf',
      nodeId: 'wp-c1',
      mac: 'c1',
      lat: 40.003,
      lng: -40.003,
    },
  ],
  edges: [
    {
      src: '0400',
      dst: 'mock-border-router',
      kind: 'route',
      uplink: true,
      source: 'border_router',
      observedAt: AS_OF,
      ageS: 0,
      stale: false,
      ...BLANK_READINGS,
      lqOut: 3,
      lqIn: 3,
      rssiDbm: -48,
      rssiOutDbm: -52,
      rssiInDbm: -48,
      pathCost: 1,
      quality: 'good',
      qualityBasis: 'rssi',
    },
    {
      src: '0800',
      dst: '0400',
      kind: 'route',
      uplink: true,
      source: 'node_reported',
      observedAt: '2026-09-22T11:40:00Z',
      ageS: 1200,
      stale: true,
      ...BLANK_READINGS,
      linkMarginDb: 14,
      rssiDbm: -80,
      rssiInDbm: -80,
      pathCost: 3,
      quality: 'fair',
      qualityBasis: 'margin',
    },
    {
      src: '0801',
      dst: '0800',
      kind: 'parent',
      uplink: true,
      source: 'sweep',
      observedAt: '2026-09-22T11:59:00Z',
      ageS: 60,
      stale: false,
      ...BLANK_READINGS,
      lqOut: 1,
      pathCost: 7,
      quality: 'weak',
      qualityBasis: 'lq',
    },
    {
      src: '0400',
      dst: '0800',
      kind: 'neighbor',
      uplink: false,
      source: 'sweep',
      observedAt: '2026-09-22T11:59:00Z',
      ageS: 60,
      stale: false,
      ...BLANK_READINGS,
      lqOut: 2,
      lqIn: 2,
      quality: 'fair',
      qualityBasis: 'lq',
    },
  ],
})

const WSBRD_IDS = new Set(['wp-a', 'wp-b'])
const THREAD_IDS = new Set(['wp-r1', 'wp-r2', 'wp-c1'])

function lines() {
  return screen.queryAllByTestId('mesh-line')
}

/** The link from `from` to `to`: its drawn line and its card. */
function link(from: string, to: string) {
  const card = screen.getAllByTestId('mesh-link-card').find(c => {
    const names = [...c.querySelectorAll('strong')].map(n => n.textContent)
    return names[0] === from && names[1] === to
  })
  if (!card) throw new Error(`no link ${from} ⟷ ${to}`)
  const hit = card.closest('[data-testid="mesh-hit"]') as HTMLElement
  return { card, hit, line: hit.previousElementSibling as HTMLElement }
}

afterEach(cleanup)

// ---------------------------------------------------------------------------
// The shared renderer, fed each stack
// ---------------------------------------------------------------------------

describe.each([
  ['Wi-SUN (wsbrd)', WSBRD, WSBRD_IDS, 2],
  ['Thread', THREAD, THREAD_IDS, 3],
] as [string, TopologyResponse, Set<string>, number][])(
  'MeshLinesLayer with a %s graph',
  (_name, data, ids, uplinks) => {
    it('draws one line per uplink, spare links hidden by default', () => {
      render(
        <MeshLinesLayer
          data={data}
          visibleNodeIds={ids}
          showAllLinks={false}
        />
      )
      expect(lines()).toHaveLength(uplinks)
    })

    it('colours every line from the band palette', () => {
      render(
        <MeshLinesLayer data={data} visibleNodeIds={ids} showAllLinks />
      )
      const palette = new Set(Object.values(MESH_QUALITY_COLORS))
      for (const line of lines()) {
        expect(palette.has(line.dataset.color!)).toBe(true)
      }
    })

    it('lays a wide transparent twin over every line to take the click', () => {
      render(
        <MeshLinesLayer data={data} visibleNodeIds={ids} showAllLinks />
      )
      const hits = screen.getAllByTestId('mesh-hit')
      expect(hits).toHaveLength(lines().length)
      for (const hit of hits) {
        expect(hit.dataset.opacity).toBe('0')
        expect(Number(hit.dataset.weight)).toBe(MESH_HIT_WEIGHT)
        expect(
          (hit.previousElementSibling as HTMLElement).dataset.positions
        ).toBe(hit.dataset.positions)
      }
    })

    it('names the mesh on every link card', () => {
      render(
        <MeshLinesLayer data={data} visibleNodeIds={ids} showAllLinks />
      )
      const mesh = data.technology === 'wisun' ? 'Wi-SUN' : 'Thread'
      for (const card of screen.getAllByTestId('mesh-link-card')) {
        expect(within(card).getByText(mesh)).toBeTruthy()
        expect(card.textContent).not.toMatch(/Seen|ago/)
      }
    })

    it('draws nothing for nodes filtered off the map', () => {
      render(
        <MeshLinesLayer
          data={data}
          visibleNodeIds={new Set()}
          showAllLinks
        />
      )
      expect(lines()).toHaveLength(0)
    })
  }
)

describe('MeshLinesLayer, Wi-SUN specifics', () => {
  beforeEach(() => {
    render(
      <MeshLinesLayer
        data={WSBRD}
        visibleNodeIds={WSBRD_IDS}
        showAllLinks={false}
      />
    )
  })

  it('bands a leaf uplink by its meshRssi, as the tree overlay did', () => {
    const { line } = link('00:00:5e:ef:10:00:00:0b', '00:00:5e:ef:10:00:00:0a')
    expect(line.dataset.color).toBe(MESH_QUALITY_COLORS.weak)
    expect(line.dataset.dash).toBe('')
  })

  it('prints the averaged meshRssi as the whole link, not under either end', () => {
    const { card, line } = link('00:00:5e:ef:10:00:00:0a', 'Gateway')
    // One reading, under the arrow: the middle of the three columns.
    const row = [...card.querySelectorAll('span')]
      .slice(-3)
      .map(c => c.textContent)
    expect(row).toEqual(['', '-60 dBm', ''])
    expect(within(card).getByText('Hops: 1')).toBeTruthy()
    expect(line.dataset.color).toBe(MESH_QUALITY_COLORS.good)
    expect(line.dataset.weight).toBe('3')
  })
})

describe('MeshLinesLayer, Thread specifics', () => {
  it('dashes the stale uplink and says it is stale', () => {
    render(
      <MeshLinesLayer
        data={THREAD}
        visibleNodeIds={THREAD_IDS}
        showAllLinks={false}
      />
    )
    const { card, line } = link('r2', 'r1')
    expect(line.dataset.dash).not.toBe('')
    expect(within(card).getByText('Not confirmed recently')).toBeTruthy()
    expect(within(card).getByText('Hops: 2')).toBeTruthy()
  })

  it('puts under each end the RSSI it receives at', () => {
    render(
      <MeshLinesLayer
        data={THREAD}
        visibleNodeIds={THREAD_IDS}
        showAllLinks={false}
      />
    )
    const cells = (card: HTMLElement) =>
      [...card.querySelectorAll('span')].map(c => c.textContent)
    // r1 hears the gateway at -48; the gateway hears r1 at -52.
    expect(cells(link('r1', 'Gateway').card)).toEqual(
      expect.arrayContaining(['-48 dBm', '-52 dBm'])
    )
    // r2 reports how it hears r1; r1's side of the link is not measured.
    expect(cells(link('r2', 'r1').card)).toEqual(
      expect.arrayContaining(['-80 dBm', '–'])
    )
  })

  it('names the ends by their node names when it has them', () => {
    render(
      <MeshLinesLayer
        data={THREAD}
        visibleNodeIds={THREAD_IDS}
        showAllLinks={false}
        nodeNames={
          new Map([
            ['wp-r1', 'N-1'],
            ['wp-r2', 'N-3'],
          ])
        }
      />
    )
    expect(link('N-3', 'N-1').card).toBeTruthy()
  })

  it('bands a child by link quality when that is all the sweep has', () => {
    render(
      <MeshLinesLayer
        data={THREAD}
        visibleNodeIds={THREAD_IDS}
        showAllLinks={false}
      />
    )
    const { card, line } = link('c1', 'r2')
    expect(line.dataset.color).toBe(MESH_QUALITY_COLORS.weak)
    expect(within(card).getByText('Hops: 3')).toBeTruthy()
  })

  it('adds the spare router link, thin and faint, when all links are on', () => {
    render(
      <MeshLinesLayer
        data={THREAD}
        visibleNodeIds={THREAD_IDS}
        showAllLinks
      />
    )
    expect(lines()).toHaveLength(4)
    const spare = link('r1', 'r2').line
    expect(spare.dataset.weight).toBe('1')
    expect(Number(spare.dataset.opacity)).toBeLessThan(0.5)
    // Spare links paint first so the uplinks sit on top.
    expect(lines()[0]).toBe(spare)
  })
})

// ---------------------------------------------------------------------------
// The connected overlay
// ---------------------------------------------------------------------------

describe('MeshOverlay', () => {
  beforeEach(() => {
    useSiteMapStore.getState().reset()
    topology.data = THREAD
    topology.byMesh = null
    topology.requested = []
    meshes.labels = null
  })

  it('draws nothing while the mesh overlay is off', () => {
    render(<MeshOverlay nodes={[{ id: 'wp-r1' }]} />)
    expect(lines()).toHaveLength(0)
  })

  it('draws the uplinks of the nodes on the map', () => {
    useSiteMapStore.getState().toggleMeshOverlay()
    render(
      <MeshOverlay
        nodes={[{ id: 'wp-r1' }, { id: 'wp-r2' }, { id: 'wp-c1' }]}
      />
    )
    expect(lines()).toHaveLength(3)
  })

  it('notes an incomplete sweep on the map', () => {
    useSiteMapStore.getState().toggleMeshOverlay()
    render(<MeshOverlay nodes={[{ id: 'wp-r1' }]} />)
    expect(screen.getByRole('status').textContent).toBe(
      'Mesh map incomplete — 1 router did not answer'
    )
  })

  it('adds no note for a complete Wi-SUN tree', () => {
    topology.data = WSBRD
    useSiteMapStore.getState().toggleMeshOverlay()
    render(<MeshOverlay nodes={[{ id: 'wp-a' }]} />)
    expect(screen.queryByRole('status')).toBeNull()
  })

  describe('on a gateway running two meshes', () => {
    const RADIOS = ['subghz', '2p4ghz']
    beforeEach(() => {
      meshes.labels = new Map([
        ['subghz', 'Wi-SUN'],
        ['2p4ghz', 'Thread'],
      ])
      topology.byMesh = { subghz: WSBRD, '2p4ghz': THREAD }
    })
    const ALL = [
      { id: 'wp-a' },
      { id: 'wp-b' },
      { id: 'wp-r1' },
      { id: 'wp-r2' },
      { id: 'wp-c1' },
    ]

    it('draws both graphs at once', () => {
      useSiteMapStore.getState().toggleMeshLayer('subghz', RADIOS)
      useSiteMapStore.getState().toggleMeshLayer('2p4ghz', RADIOS)
      render(<MeshOverlay nodes={ALL} />)
      expect(new Set(topology.requested)).toEqual(new Set(RADIOS))
      const both = lines().length

      cleanup()
      topology.requested = []
      useSiteMapStore.getState().toggleMeshLayer('2p4ghz', RADIOS)
      render(<MeshOverlay nodes={ALL} />)
      expect(topology.requested).toEqual(['subghz'])
      expect(lines().length).toBeLessThan(both)
    })

    it('names the mesh in its coverage note when both are drawn', () => {
      useSiteMapStore.getState().toggleMeshLayer('subghz', RADIOS)
      useSiteMapStore.getState().toggleMeshLayer('2p4ghz', RADIOS)
      render(<MeshOverlay nodes={ALL} />)
      expect(screen.getByRole('status').textContent).toBe(
        'Thread: Mesh map incomplete — 1 router did not answer'
      )
    })
  })
})

describe('MeshLinesLayer on a touch screen', () => {
  it('puts the link details in a tap popup instead of a hover tooltip', () => {
    const original = window.matchMedia
    window.matchMedia = ((query: string) => ({
      ...original(query),
      matches: query.includes('pointer: coarse'),
    })) as typeof window.matchMedia
    try {
      render(
        <MeshLinesLayer
          data={THREAD}
          visibleNodeIds={THREAD_IDS}
          showAllLinks={false}
        />
      )
      expect(screen.queryAllByTestId('mesh-tooltip')).toHaveLength(0)
      const popups = screen.getAllByTestId('mesh-popup')
      expect(popups).toHaveLength(3)
      expect(
        within(popups[1]!).getByText('Not confirmed recently')
      ).toBeTruthy()
    } finally {
      window.matchMedia = original
    }
  })
})

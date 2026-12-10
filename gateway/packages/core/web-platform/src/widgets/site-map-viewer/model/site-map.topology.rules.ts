// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Mesh map display rules — one renderer for both mesh stacks.
 *
 * The server hands over a graph (nodes, edges, per-edge readings) and has
 * already banded every edge: link margin first, RSSI on the percent curve
 * second, the Thread link-quality index last. These rules only turn that
 * graph into styled lines: colour from the band, weight from the band and
 * whether the edge is a node's uplink, a dash when the reading is stale,
 * and the popup's content: the mesh's name, the two ends by name with the
 * RSSI each receives at, and the link's hop depth. No rule asks which stack
 * produced the graph beyond naming it. RSSI is printed in dBm only: the
 * percent curve is a Wi-SUN 915 MHz calibration and would mislabel a 2.4 GHz
 * Thread reading.
 */

import { NO_READING_RSSI } from '../../../entities/device/model/device.rules'
import { MESH_PROTOCOL_LABEL } from '../../../shared/lib/mesh-protocol'
import type {
  MeshLine,
  MeshLinkDetails,
  MeshLineOptions,
  MeshLinkQuality,
  MeshMapEdge,
  MeshMapNode,
  MeshTechnology,
  TopologyResponse,
} from './site-map.topology.types'

/** The palette the map has always used for signal bands. */
export const MESH_QUALITY_COLORS: Record<MeshLinkQuality, string> = {
  good: '#15803D',
  fair: '#CA8A04',
  weak: '#DC2626',
  unknown: '#6B7280',
}

const UPLINK_WEIGHT: Record<MeshLinkQuality, number> = {
  good: 3,
  fair: 2,
  weak: 2,
  unknown: 1,
}

const UPLINK_OPACITY = 0.85
const SPARE_OPACITY = 0.45
const STALE_OPACITY = 0.6
const SPARE_WEIGHT = 1
const STALE_DASH = '6 6'

/** Where a click lands: invisible, and wide enough for a finger. */
export const MESH_HIT_WEIGHT = 24

/** A reading, or null for none (the firmware's -255 is "never measured"). */
function reading(rssiDbm: number | null | undefined): number | null {
  if (rssiDbm === null || rssiDbm === undefined) return null
  return rssiDbm <= NO_READING_RSSI ? null : Math.round(rssiDbm)
}

function nodeName(
  node: MeshMapNode,
  names: ReadonlyMap<string, string> | undefined
): string {
  if (node.role === 'border_router') return 'Gateway'
  const name = node.nodeId ? names?.get(node.nodeId) : undefined
  return name ?? node.mac ?? node.key
}

/**
 * Each node's hops to the border router, following uplinks. A node whose
 * uplinks do not reach it (a loop, an unplaced parent) has none.
 */
export function meshDepths(data: TopologyResponse): Map<string, number> {
  const uplinkOf = new Map<string, string>()
  for (const edge of data.edges) {
    if (edge.uplink && !uplinkOf.has(edge.src)) uplinkOf.set(edge.src, edge.dst)
  }
  const depths = new Map<string, number>()
  for (const node of data.nodes) {
    if (node.role === 'border_router') depths.set(node.key, 0)
  }
  for (const node of data.nodes) {
    const path: string[] = []
    let at: string | undefined = node.key
    while (
      at !== undefined &&
      !depths.has(at) &&
      path.length <= data.nodes.length
    ) {
      path.push(at)
      at = uplinkOf.get(at)
    }
    const base = at === undefined ? undefined : depths.get(at)
    if (base === undefined) continue
    path.reverse().forEach((key, i) => depths.set(key, base + i + 1))
  }
  return depths
}

/** The popup's content for one edge: the same essentials on either stack. */
export function describeMeshLink(
  edge: MeshMapEdge,
  src: MeshMapNode,
  dst: MeshMapNode,
  technology: MeshTechnology | null,
  depths: ReadonlyMap<string, number>,
  names?: ReadonlyMap<string, string>
): MeshLinkDetails {
  const atSrc = reading(edge.rssiInDbm)
  const atDst = reading(edge.rssiOutDbm)
  return {
    mesh: technology ? MESH_PROTOCOL_LABEL[technology] : null,
    from: { name: nodeName(src, names), rssiDbm: atSrc },
    to: { name: nodeName(dst, names), rssiDbm: atDst },
    linkRssiDbm:
      atSrc === null && atDst === null ? reading(edge.rssiDbm) : null,
    hops: depths.get(src.key) ?? null,
    stale: edge.stale,
  }
}

function position(node: MeshMapNode): [number, number] | null {
  if (node.lat === null || node.lng === null) return null
  return [node.lat, node.lng]
}

function isVisible(node: MeshMapNode, visible: ReadonlySet<string>): boolean {
  return node.nodeId === null || visible.has(node.nodeId)
}

/**
 * Reduce the topology response to the lines to draw, spare links first so
 * the uplinks paint over them.
 *
 * An uplink is kept when its own node is on the map — it may still end at a
 * parent the filters hide, as the tree overlay always did. A spare link is
 * kept only when both of its ends are on the map.
 */
export function buildMeshLines(
  data: TopologyResponse,
  { visibleNodeIds, showAllLinks, nodeNames }: MeshLineOptions
): MeshLine[] {
  const nodes = new Map(data.nodes.map(n => [n.key, n]))
  const depths = meshDepths(data)
  const lines: MeshLine[] = []

  for (const edge of data.edges) {
    if (!edge.uplink && !showAllLinks) continue
    const src = nodes.get(edge.src)
    const dst = nodes.get(edge.dst)
    if (!src || !dst) continue
    const from = position(src)
    const to = position(dst)
    if (!from || !to) continue
    if (!isVisible(src, visibleNodeIds)) continue
    if (!edge.uplink && !isVisible(dst, visibleNodeIds)) continue

    const opacity = edge.stale
      ? STALE_OPACITY
      : edge.uplink
        ? UPLINK_OPACITY
        : SPARE_OPACITY
    lines.push({
      key: `${edge.src}>${edge.dst}:${edge.kind}`,
      positions: [from, to],
      color: MESH_QUALITY_COLORS[edge.quality],
      weight: edge.uplink ? UPLINK_WEIGHT[edge.quality] : SPARE_WEIGHT,
      opacity: edge.uplink ? opacity : Math.min(opacity, SPARE_OPACITY),
      dashArray: edge.stale ? STALE_DASH : undefined,
      uplink: edge.uplink,
      stale: edge.stale,
      quality: edge.quality,
      details: describeMeshLink(
        edge,
        src,
        dst,
        data.technology,
        depths,
        nodeNames
      ),
    })
  }

  return [...lines.filter(l => !l.uplink), ...lines.filter(l => l.uplink)]
}

/**
 * A one-line note when the graph is known to be partial, or null.
 *
 * Only a stack that sweeps the mesh can name what it missed. An empty
 * graph is never vouched complete either, but an empty map already says
 * "nothing reported" on its own, so it gets no note.
 */
export function describeMeshCoverage(data: TopologyResponse): string | null {
  if (data.complete) return null
  const missed = data.unreachable.length
  if (missed === 0) {
    return data.edges.length > 0 ? 'Mesh map may be incomplete' : null
  }
  return `Mesh map incomplete — ${missed} router${missed === 1 ? '' : 's'} did not answer`
}

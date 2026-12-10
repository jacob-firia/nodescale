// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Mesh map types — the generated `/nodes/topology` response, plus the
 * view model one drawn line is reduced to.
 *
 * The response describes either mesh stack in one shape: a Wi-SUN parent
 * tree and a Thread router graph both arrive as nodes and edges, each edge
 * carrying whatever link readings its stack could supply. Nothing below
 * branches on the stack except the one place it is named for a person.
 */

import type {
  MeshMapEdge,
  MeshMapNode,
  TopologyLink,
  TopologyResponse,
} from '../../../shared/api/generated/types.gen'

export type { MeshMapEdge, MeshMapNode, TopologyLink, TopologyResponse }

export type MeshLinkQuality = MeshMapEdge['quality']
export type MeshTechnology = NonNullable<TopologyResponse['technology']>

/** One end of a link: who it is, and how it hears the other end. */
export interface MeshLinkEnd {
  readonly name: string
  /** RSSI this end receives the other end at; null when not measured. */
  readonly rssiDbm: number | null
}

/**
 * What a link's popup says, the same for both stacks: the mesh, the two ends
 * by name with the RSSI each one receives at, and how deep the link sits.
 */
export interface MeshLinkDetails {
  /** "Wi-SUN" or "Thread"; null when the gateway did not say. */
  readonly mesh: string | null
  /** The end farther from the gateway (an uplink's node). */
  readonly from: MeshLinkEnd
  /** The end nearer the gateway (an uplink's parent or next hop). */
  readonly to: MeshLinkEnd
  /**
   * A reading of the link as a whole, set only when neither end's is known:
   * a Wi-SUN node reports one RSSI that averages both directions.
   */
  readonly linkRssiDbm: number | null
  /** Hops from `from` to the gateway, when its uplinks lead there. */
  readonly hops: number | null
  /** The mesh has not re-confirmed the link lately. */
  readonly stale: boolean
}

/** One polyline on the map, fully styled, with its popup content. */
export interface MeshLine {
  readonly key: string
  readonly positions: readonly [[number, number], [number, number]]
  readonly color: string
  readonly weight: number
  readonly opacity: number
  /** Leaflet dash pattern, set only for a stale edge. */
  readonly dashArray: string | undefined
  readonly uplink: boolean
  readonly stale: boolean
  readonly quality: MeshLinkQuality
  readonly details: MeshLinkDetails
}

export interface MeshLineOptions {
  /** Nodes currently on the map; lines to anything else are dropped. */
  readonly visibleNodeIds: ReadonlySet<string>
  /** Draw the spare links too, not just each node's uplink. */
  readonly showAllLinks: boolean
  /** Node names by id, so a link names its ends as the map does. */
  readonly nodeNames?: ReadonlyMap<string, string>
}

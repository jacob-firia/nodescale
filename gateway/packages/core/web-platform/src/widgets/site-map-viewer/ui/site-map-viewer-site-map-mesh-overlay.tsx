// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * Mesh overlay — the mesh graph drawn on the site map.
 *
 * One renderer serves both mesh stacks. `MeshLinesLayer` draws whatever
 * graph it is given, Wi-SUN parent tree or Thread router mesh alike; the
 * styling and tooltip text come from the topology rules, which read the
 * per-edge band and readings rather than the stack. Each line is drawn
 * twice: the visible line, and a transparent wide twin that takes the hover
 * or tap and opens the link's card. `MeshOverlay` is the
 * connected shell: store toggles, one query and one layer per mesh drawn (a
 * gateway running Wi-SUN and Thread can draw either or both), and the
 * coverage notes.
 */

import { useMediaQuery } from '@mantine/hooks'
import { Fragment } from 'react'
import { createPortal } from 'react-dom'
import { Polyline, Popup, Tooltip, useMap } from './site-map-viewer-leaflet'

import { useMeshLabels } from '../../../entities/mesh'
import { useSiteMapStore } from '../api/site-map.store'
import { useSiteMapTopology } from '../api/site-map.topology.queries'
import {
  MESH_HIT_WEIGHT,
  buildMeshLines,
  describeMeshCoverage,
} from '../model/site-map.topology.rules'
import { drawnMeshes } from '../model/site-map.mesh-layers.rules'
import type {
  MeshLinkDetails,
  TopologyResponse,
} from '../model/site-map.topology.types'

import styles from './site-map-viewer-site-map-mesh-overlay.module.css'

interface MeshLinesLayerProps {
  readonly data: TopologyResponse
  readonly visibleNodeIds: ReadonlySet<string>
  readonly showAllLinks: boolean
  /** Node names by id, so a link's popup names its ends. */
  readonly nodeNames?: ReadonlyMap<string, string>
  /** Prefixes every line's key, so two meshes' graphs never share one. */
  readonly keyPrefix?: string
}

export function MeshLinesLayer({
  data,
  visibleNodeIds,
  showAllLinks,
  nodeNames,
  keyPrefix = '',
}: MeshLinesLayerProps): React.ReactElement {
  const lines = buildMeshLines(data, {
    visibleNodeIds,
    showAllLinks,
    nodeNames,
  })
  // A hover tooltip cannot be read on a touch screen: the tap that opens it
  // is followed by a synthetic mouseout that closes it again. Touch gets the
  // same content in a popup, which a tap opens and the next tap elsewhere
  // closes. Read synchronously so the first render already binds the right
  // one, and key the lines by it: Leaflet's unbindTooltip leaves the
  // tooltip's focus listeners on the path, so swapping a bound tooltip for a
  // popup on the same layer throws on the next tap. A fresh layer has no
  // such leftovers.
  const touch =
    useMediaQuery('(pointer: coarse)', undefined, {
      getInitialValueInEffect: false,
    }) ?? false
  return (
    <>
      {lines.map(line => {
        const key = `${keyPrefix}${line.key}${touch ? ':touch' : ''}`
        return (
          <Fragment key={key}>
            <Polyline
              positions={[...line.positions]}
              pathOptions={{
                color: line.color,
                weight: line.weight,
                opacity: line.opacity,
                dashArray: line.dashArray,
              }}
              interactive={false}
              pane="overlayPane"
            />
            {/* The drawn line is a few pixels wide, too thin to hit with a
                mouse, let alone a finger. A transparent wide twin on top
                takes the hover and the tap. */}
            <Polyline
              positions={[...line.positions]}
              pathOptions={{
                color: line.color,
                weight: MESH_HIT_WEIGHT,
                opacity: 0,
              }}
              pane="overlayPane"
            >
              {touch ? (
                <Popup>
                  <MeshLinkCard details={line.details} />
                </Popup>
              ) : (
                <Tooltip sticky>
                  <MeshLinkCard details={line.details} />
                </Tooltip>
              )}
            </Polyline>
          </Fragment>
        )
      })}
    </>
  )
}

function formatRssi(dbm: number | null): string {
  return dbm === null ? '–' : `${dbm} dBm`
}

/**
 * One link: the mesh, then the two ends by name with the RSSI each one
 * receives at directly below it (or, when there is one reading for both
 * directions, that one under the arrow), then the hop count.
 */
export function MeshLinkCard({
  details,
}: {
  readonly details: MeshLinkDetails
}): React.ReactElement {
  const { mesh, from, to, linkRssiDbm, hops, stale } = details
  return (
    <div className={styles.linkCard} data-testid="mesh-link-card">
      {mesh && <div className={styles.linkMesh}>{mesh}</div>}
      <div className={styles.linkEnds}>
        <strong>{from.name}</strong>
        <span className={styles.linkArrow} aria-hidden>
          ⟷
        </span>
        <strong>{to.name}</strong>
        {linkRssiDbm === null ? (
          <>
            <span title={`${from.name} receives at`}>
              {formatRssi(from.rssiDbm)}
            </span>
            <span />
            <span title={`${to.name} receives at`}>
              {formatRssi(to.rssiDbm)}
            </span>
          </>
        ) : (
          // One reading for both directions (Wi-SUN averages them): under
          // the arrow, belonging to neither end.
          <>
            <span />
            <span title="Both directions, averaged">
              {formatRssi(linkRssiDbm)}
            </span>
            <span />
          </>
        )}
      </div>
      {hops !== null && <div>Hops: {hops}</div>}
      {stale && <div className={styles.linkStale}>Not confirmed recently</div>}
    </div>
  )
}

interface MeshCoverageNoteProps {
  readonly note: string
  /** Which note this is, top down, when two meshes each have one. */
  readonly slot?: number
}

/** Each further note sits below the one before it. */
const NOTE_SLOT_PX = 32

/** A partial-graph warning pinned to the top of the map. */
export function MeshCoverageNote({
  note,
  slot = 0,
}: MeshCoverageNoteProps): React.ReactPortal {
  const map = useMap()
  return createPortal(
    <div
      className={styles.coverageNote}
      role="status"
      style={slot > 0 ? { top: 12 + slot * NOTE_SLOT_PX } : undefined}
    >
      {note}
    </div>,
    map.getContainer()
  )
}

interface MeshOverlayProps {
  readonly nodes: { id: string; name?: string }[]
}

export function MeshOverlay({
  nodes,
}: MeshOverlayProps): React.ReactElement | null {
  const meshOverlayVisible = useSiteMapStore(s => s.meshOverlayVisible)
  const hiddenMeshes = useSiteMapStore(s => s.hiddenMeshes)
  const labels = useMeshLabels()
  const meshes = drawnMeshes(
    { meshOverlayVisible, hiddenMeshes },
    labels ? [...labels.keys()] : null
  )
  if (meshes.length === 0) return null

  const visibleNodeIds = new Set(nodes.map(w => w.id))
  const nodeNames = new Map(
    nodes.flatMap(w => (w.name ? [[w.id, w.name] as const] : []))
  )
  return (
    <>
      {meshes.map((mesh, slot) => (
        <MeshGraph
          key={mesh ?? 'only'}
          mesh={mesh}
          // Name the mesh in its note only when two could be meant.
          label={meshes.length > 1 && mesh ? (labels?.get(mesh) ?? mesh) : null}
          slot={slot}
          visibleNodeIds={visibleNodeIds}
          nodeNames={nodeNames}
        />
      ))}
    </>
  )
}

/** One mesh's graph and its coverage note. */
function MeshGraph({
  mesh,
  label,
  slot,
  visibleNodeIds,
  nodeNames,
}: {
  readonly mesh: string | null
  readonly label: string | null
  readonly slot: number
  readonly visibleNodeIds: ReadonlySet<string>
  readonly nodeNames: ReadonlyMap<string, string>
}): React.ReactElement | null {
  const { data } = useSiteMapTopology(true, mesh)
  if (!data) return null

  const note = describeMeshCoverage(data)
  return (
    <>
      <MeshLinesLayer
        data={data}
        visibleNodeIds={visibleNodeIds}
        nodeNames={nodeNames}
        // Spare router links (a Thread mesh's unused router-to-router
        // paths) stay off the map, which draws the links that carry
        // traffic. The renderer still draws them when asked.
        showAllLinks={false}
        keyPrefix={mesh ? `${mesh}:` : ''}
      />
      {note && (
        <MeshCoverageNote
          note={label ? `${label}: ${note}` : note}
          slot={slot}
        />
      )}
    </>
  )
}

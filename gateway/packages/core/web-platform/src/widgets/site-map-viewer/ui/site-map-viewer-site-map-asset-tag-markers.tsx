// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * AssetTagMarkers — renders chip DivIcons for asset tags, colored by their
 * commissioned type. Both confidence levels share the chip + IconTag glyph;
 * only single-anchor tags carry the dashed-circle corner badge plus a dashed
 * affiliation Polyline. The chip fill color derives from the tag's type as
 * its pack describes it (`tag-type-presentation.ts`); uncommissioned tags get
 * neutral grey.
 *
 * Hovering any marker reveals the type legend in the bottom-left corner.
 *
 * Visibility is gated by `selectAssetTagsRendered`: the operator's own
 * `assetTagsVisible` preference, OR a claim held by an embedded preview that
 * needs the layer regardless of that preference.
 */

import { useMemo, useState } from 'react'
import L from 'leaflet'
import { Marker, Polyline, Tooltip, useMap } from './site-map-viewer-leaflet'

import { assetTagTypePresentation } from '../../../entities/asset-tag/model/tag-type-presentation'
import { useAssetTagList } from '../../../entities/asset-tag/api/asset-tag.queries'
import { useNodeList } from '../../../entities/node/api/use-node-list'

import { selectAssetTagsRendered, useSiteMapStore } from '../api/site-map.store'
import {
  SINGLE_ANCHOR_AFFILIATION_PATH_OPTIONS,
  SINGLE_ANCHOR_TAG_CHIP_RADIUS_PX,
} from '../model/site-map.constants'
import {
  getSingleAnchorTagDivIcon,
  getTriangulatedTagDivIcon,
} from './asset-tag-chip-icons'
import { SiteMapLegend } from './site-map-viewer-site-map-legend'
import styles from './site-map-viewer-site-map-asset-tag-markers.module.css'
import {
  type AssetTagMarkerVM,
  type SingleAnchorAssetTagMarkerVM,
  toAssetTagMarkerVMs,
} from './site-map-viewer-site-map-asset-tag-markers.vm'

const PAGE_SIZE = 500

function projectFromAnchor(
  map: L.Map,
  anchor: readonly [number, number],
  angleDeg: number,
  distancePx: number
): [number, number] {
  const anchorLatLng = L.latLng(anchor[0], anchor[1])
  const anchorPx = map.latLngToContainerPoint(anchorLatLng)
  const angleRad = (angleDeg * Math.PI) / 180
  const dx = Math.cos(angleRad) * distancePx
  const dy = Math.sin(angleRad) * distancePx
  const ll = map.containerPointToLatLng(
    L.point(anchorPx.x + dx, anchorPx.y + dy)
  )
  return [ll.lat, ll.lng]
}

export function AssetTagMarkers(): React.ReactElement | null {
  const visible = useSiteMapStore(selectAssetTagsRendered)
  const tagsQuery = useAssetTagList({ page: 1, pageSize: PAGE_SIZE })
  const nodesQuery = useNodeList({ page: 1, pageSize: PAGE_SIZE })
  const [hoveredMac, setHoveredMac] = useState<string | null>(null)

  const markers = useMemo<readonly AssetTagMarkerVM[]>(() => {
    if (!visible || !tagsQuery.data || !nodesQuery.data) return []
    return toAssetTagMarkerVMs({
      tags: tagsQuery.data.items,
      nodes: nodesQuery.data.items,
    })
  }, [visible, tagsQuery.data, nodesQuery.data])

  if (!visible || markers.length === 0) return null

  return (
    <>
      {markers.map(m => {
        const presentation = assetTagTypePresentation(m.commissionedType)
        return m.kind === 'triangulated' ? (
          <Marker
            key={m.mac}
            position={m.center as [number, number]}
            icon={getTriangulatedTagDivIcon(m.commissionedType)}
            pane="assetTagPane"
            eventHandlers={{
              mouseover: () => setHoveredMac(m.mac),
              mouseout: () => setHoveredMac(null),
            }}
          >
            <Tooltip sticky direction="top" offset={[0, -8]}>
              <div className={styles.tooltip}>
                {m.label != null && (
                  <div className={styles['tooltip-label']}>{m.label}</div>
                )}
                <div
                  className={styles['tooltip-type-chip']}
                  style={{ background: presentation.color }}
                >
                  {presentation.label}
                </div>
                <div className={styles.mac}>{m.macFormatted}</div>
                <div className={styles.meta}>
                  {m.rssiLabel} · {m.nodeName}
                </div>
              </div>
            </Tooltip>
          </Marker>
        ) : (
          <SingleAnchorMark
            key={m.mac}
            vm={m}
            onMouseover={() => setHoveredMac(m.mac)}
            onMouseout={() => setHoveredMac(null)}
          />
        )
      })}
      <SiteMapLegend
        visible={hoveredMac !== null}
        mapTypes={markers.map(m => m.commissionedType)}
      />
    </>
  )
}

/**
 * Single-anchor tag mark — Marker + DivIcon at the per-tag offset, plus a
 * dashed affiliation Polyline back to the anchor's position. The pixel
 * offset is computed against the live Map's projection so the ring is
 * fixed-pixel-radius regardless of zoom.
 */
export function SingleAnchorMark({
  vm,
  onMouseover,
  onMouseout,
}: {
  vm: SingleAnchorAssetTagMarkerVM
  onMouseover?: () => void
  onMouseout?: () => void
}): React.ReactElement {
  const map = useMap()
  const presentation = assetTagTypePresentation(vm.commissionedType)

  const { offsetLatLng, polylineEnd } = useMemo(
    () => ({
      offsetLatLng: projectFromAnchor(
        map,
        vm.anchorLatLng,
        vm.angleDeg,
        vm.ringRadiusPx
      ),
      polylineEnd: projectFromAnchor(
        map,
        vm.anchorLatLng,
        vm.angleDeg,
        vm.ringRadiusPx - SINGLE_ANCHOR_TAG_CHIP_RADIUS_PX
      ),
    }),
    [map, vm.anchorLatLng, vm.angleDeg, vm.ringRadiusPx]
  )

  return (
    <>
      <Polyline
        positions={[vm.anchorLatLng as [number, number], polylineEnd]}
        pathOptions={SINGLE_ANCHOR_AFFILIATION_PATH_OPTIONS}
        pane="assetTagPane"
        interactive={false}
      />
      <Marker
        position={offsetLatLng}
        icon={getSingleAnchorTagDivIcon(vm.commissionedType)}
        pane="assetTagPane"
        eventHandlers={{
          mouseover: onMouseover,
          mouseout: onMouseout,
        }}
      >
        <Tooltip sticky direction="top" offset={[0, -8]}>
          <div className={styles.tooltip}>
            {vm.label != null && (
              <div className={styles['tooltip-label']}>{vm.label}</div>
            )}
            <div
              className={styles['tooltip-type-chip']}
              style={{ background: presentation.color }}
            >
              {presentation.label}
            </div>
            <div className={styles.mac}>{vm.macFormatted}</div>
            <div className={styles.meta}>
              {vm.rssiLabel} · {vm.nodeName}
            </div>
            <div className={styles['tooltip-disclaimer']}>
              Location approximate — near this node
            </div>
          </div>
        </Tooltip>
      </Marker>
    </>
  )
}

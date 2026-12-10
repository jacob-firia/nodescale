// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * NodeMarkers Component
 *
 * Renders all node markers on the map.
 * Tracks zoom level to show/hide device name labels (visible at zoom >= DETAIL_ZOOM_THRESHOLD),
 * and, while they show, which side of its marker each name goes so that no
 * two names run into each other or under a map control.
 */

import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useMap } from './site-map-viewer-leaflet'
import type { NodeSummaryDomainEntry as NodeSummary } from '../../../entities/node/model/node-summary.types'
import { NodeMarker } from './site-map-viewer-site-map-node-marker'
import {
  DETAIL_ZOOM_THRESHOLD,
  ICON_SIZE,
} from '../model/site-map.constants'
import {
  placeLabels,
  type LabelPlacement,
} from '../model/label-placement.rules'
import { LABEL_FONT_SIZE, LABEL_GAP } from '../model/node-icons.rules'
import { mapControlBoxes } from './site-map-viewer-map-control-boxes'

interface NodeMarkersProps {
  readonly nodes: NodeSummary[]
  readonly onNodeClick?: (nodeId: string) => void
}

const LABEL_FONT = `600 ${LABEL_FONT_SIZE}px Inter, sans-serif`
/**
 * The height of a name's ink, which is what the clearances are measured to:
 * about the font size (a capital and a descender), not its line box.
 */
const LABEL_HEIGHT = LABEL_FONT_SIZE

let measureContext: OffscreenCanvasRenderingContext2D | null | undefined

/**
 * A name's width at the label's font. Measured where the browser can; a test
 * environment without a canvas estimates it from the length.
 */
function labelWidth(name: string): number {
  if (measureContext === undefined) {
    measureContext =
      typeof OffscreenCanvas === 'undefined'
        ? null
        : new OffscreenCanvas(1, 1).getContext('2d')
    if (measureContext) measureContext.font = LABEL_FONT
  }
  return measureContext
    ? measureContext.measureText(name).width
    : name.length * LABEL_FONT_SIZE * 0.6
}

function samePlacements(
  a: ReadonlyMap<string, LabelPlacement>,
  b: ReadonlyMap<string, LabelPlacement>
): boolean {
  if (a.size !== b.size) return false
  for (const [id, side] of a) if (b.get(id) !== side) return false
  return true
}

const NO_PLACEMENTS: ReadonlyMap<string, LabelPlacement> = new Map()

export function NodeMarkers({
  nodes,
  onNodeClick,
}: NodeMarkersProps): React.ReactElement {
  const map = useMap()
  const [showLabel, setShowLabel] = useState(
    () => map.getZoom() >= DETAIL_ZOOM_THRESHOLD
  )
  const [placements, setPlacements] = useState(NO_PLACEMENTS)

  const place = useCallback(() => {
    const labelled = nodes.flatMap(w => {
      if (w.lat === null || w.lng === null || !w.name) return []
      const point = map.latLngToContainerPoint([w.lat, w.lng])
      return [{ id: w.id, x: point.x, y: point.y, labelWidth: labelWidth(w.name) }]
    })
    const next = placeLabels(labelled, {
      markerSize: ICON_SIZE.NORMAL,
      labelHeight: LABEL_HEIGHT,
      labelGap: LABEL_GAP,
      // The controls, and the gateway, which a name must not run under either.
      obstacles: mapControlBoxes(map, '.custom-gateway-marker'),
    })
    setPlacements(prev => (samePlacements(prev, next) ? prev : next))
  }, [map, nodes])

  // Place once the markers are on the map, and again whenever they move.
  useEffect(() => {
    if (showLabel) place()
  }, [showLabel, place])

  // Registered once, reading the latest `place` through a ref. Listeners
  // taken off and put back at every render miss a view change made in the
  // same commit (the page's opening fit), which leaves the names placed for
  // the view before it.
  const placeRef = useRef(place)
  placeRef.current = place
  useEffect(() => {
    const labelled = () => map.getZoom() >= DETAIL_ZOOM_THRESHOLD
    const onZoom = () => setShowLabel(labelled())
    const onView = () => {
      if (labelled()) placeRef.current()
    }
    map.on('zoom', onZoom)
    map.on('zoomend moveend resize', onView)
    return () => {
      map.off('zoom', onZoom)
      map.off('zoomend moveend resize', onView)
    }
  }, [map])

  return (
    <>
      {nodes.length > 0 &&
        nodes.map(node => (
          <NodeMarker
            key={node.id}
            node={node}
            onNodeClick={onNodeClick}
            showLabel={showLabel}
            labelPlacement={placements.get(node.id) ?? 'below'}
          />
        ))}
    </>
  )
}
